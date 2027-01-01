//! Local-base CGI client for `/cgi-bin/devm_request.cgi` requests 107
//! (`loginPassword` auth) and 108 (`vianaID + cert` registration).
//!
//! Post-SIP-REGISTER step: see `docs/PROTOCOL.md`.
//! This is what makes the pair *stick*: 108 plants our `viana_id` + `cert`
//! into the base's `securitysettings.db.baseinfo` so future VIANA-cloud
//! kicks from us are recognised as a known terminal.
//!
//! Wire shape:
//!   * Every call has two steps. `POST /cgi-bin/devm_request.cgi` only queues
//!     the request: its `{"detail":"","result":0}` means "accepted". The real
//!     answer (wrong password, the base's vianaID) comes from polling
//!     `POST /cgi-bin/devm_confirm_result.cgi` with the same code and no
//!     `data`, where `result: 1` means "not ready yet".
//!   * TLS: the base ships a self-signed cert; we accept any cert (LAN-only
//!     traffic, MAC-bound, the threat model is "anyone with LAN access can
//!     replay anyway").
//!   * Method: POST
//!   * Content-Type: `application/x-www-form-urlencoded`
//!   * Body: `sipnum=<MAC>@<sessionID>&request={"request":<code>,"inHouse":true,"data":{...}}`
//!   * Response: JSON with at minimum `{"result":<int>}` plus request-specific fields.
//!
//! The arm mode and the window sensors (requests 105, 202, 402, 5 and 6)
//! follow iot-develop-ja/panasonic-doorphone (MIT); see `NOTICE`.

use serde::{Deserialize, Serialize};
use serde_json::json;
use std::time::Duration;
use tracing::{debug, info, warn};

const REQUEST_TIMEOUT: Duration = Duration::from_secs(5);

/// `result` of `devm_confirm_result.cgi` while the base is still working.
pub const RESULT_PENDING: i32 = 1;
/// The base is busy with something else, such as its own settings screen.
pub const RESULT_BUSY: i32 = 100;

const REQUEST_SETUP_START: u32 = 5;
const REQUEST_SETUP_END: u32 = 6;
const REQUEST_HOME_INFO: u32 = 105;
const REQUEST_SET_ARM_MODE: u32 = 202;
const REQUEST_SENSOR_LIST: u32 = 402;
const DATA_INTERFACE_VER: u32 = 20350;
/// `deviceKind` of a window or door sensor.
const KIND_WINDOW_SENSOR: i64 = 4;
const SET_ARM_ATTEMPTS: u32 = 3;
/// No new attempt after this: whoever asked may have given up by then.
const SET_ARM_LIMIT: Duration = Duration::from_secs(15);

/// Waits between confirm polls. The official app starts with the same values.
const CONFIRM_WAITS_MS: [u64; 7] = [500, 500, 500, 500, 1000, 1000, 2000];

/// What we send + what we get back, paired up.
#[derive(Debug, Clone)]
pub struct LocalCgiClient {
    /// `https://<base_ip>`
    origin: String,
    /// Same synthetic MAC the SIP MESSAGE used. Goes into the `sipnum=`
    /// portion of the form body.
    synthetic_mac: String,
    http: reqwest::Client,
}

impl LocalCgiClient {
    pub fn new(base_ip: std::net::Ipv4Addr, synthetic_mac: String) -> reqwest::Result<Self> {
        let http = reqwest::Client::builder()
            .timeout(REQUEST_TIMEOUT)
            // Base ships a self-signed cert. LAN-only traffic; we don't ship a CA.
            .danger_accept_invalid_certs(true)
            .build()?;
        Ok(Self {
            origin: format!("https://{base_ip}"),
            synthetic_mac,
            http,
        })
    }

    /// One POST. The body is literally `sipnum=<..>&request=<RAW-JSON>`, not
    /// URL-encoded, yet the Content-Type has to be `application/json`.
    async fn post(
        &self,
        cgi: &str,
        sipnum: &str,
        code: u32,
        data: Option<&serde_json::Value>,
    ) -> reqwest::Result<serde_json::Value> {
        let mut request_obj = json!({ "request": code, "inHouse": true });
        if let Some(data) = data {
            request_obj["data"] = data.clone();
        }
        let request_json = serde_json::to_string_pretty(&request_obj)
            .unwrap_or_else(|_| request_obj.to_string());
        let value: serde_json::Value = self
            .http
            .post(format!("{}/cgi-bin/{cgi}", self.origin))
            .header(reqwest::header::CONTENT_TYPE, "application/json")
            .header(reqwest::header::ACCEPT, "application/json")
            .body(format!("sipnum={sipnum}&request={request_json}"))
            .send()
            .await?
            .error_for_status()?
            .json()
            .await?;
        // The answer to 108 holds the base's id and cert: log the shape only.
        let fields: Vec<&String> = value
            .get("data")
            .and_then(|d| d.as_object())
            .map(|d| d.keys().collect())
            .unwrap_or_default();
        if matches!(code, 107 | 108) {
            info!(cgi, code, result = result_of(&value), ?fields, "CGI response");
        } else {
            debug!(cgi, code, result = result_of(&value), ?fields, "CGI response");
        }
        Ok(value)
    }

    /// Queue a request, then poll for its answer. Returns the refusal if the
    /// base does not accept it, and the last (pending) answer if the base never
    /// finishes.
    async fn call(
        &self,
        sipnum: &str,
        code: u32,
        data: impl Into<Option<serde_json::Value>>,
    ) -> reqwest::Result<serde_json::Value> {
        let data = data.into();
        let accepted = self.post("devm_request.cgi", sipnum, code, data.as_ref()).await?;
        if result_of(&accepted) != 0 {
            return Ok(accepted);
        }
        let mut answer = self.post("devm_confirm_result.cgi", sipnum, code, None).await?;
        for ms in CONFIRM_WAITS_MS {
            if result_of(&answer) != RESULT_PENDING {
                break;
            }
            tokio::time::sleep(Duration::from_millis(ms)).await;
            answer = self.post("devm_confirm_result.cgi", sipnum, code, None).await?;
        }
        Ok(answer)
    }

    /// Request 107 / 0x6b — submit the user's base login password (the one
    /// they set on the base's own menu). Authenticates
    /// the bridge to the base for the upcoming 108 call.
    pub async fn login(&self, login_password: &str) -> reqwest::Result<LoginResponse> {
        let value = self
            .call(&self.synthetic_mac, 107, json!({ "loginPassword": login_password }))
            .await?;
        Ok(serde_json::from_value(value).unwrap_or_default())
    }

    /// Request 108 / 0x6c — plant our `viana_id` + `cert` into the base's
    /// `baseinfo` row and learn the base's own id. After this succeeds, the
    /// base recognises future VIANA-cloud kicks from us as a known terminal.
    ///
    /// `viana_id` is our 16-digit decimal device id (recovered from
    /// `kiki.dat`); `cert` is the matching certificate. Both come out of
    /// the mint flow; see `viana_protocol::mint`.
    ///
    /// Like the official app, a new handset signs as `<MAC>`. When the base
    /// never finishes that, sign as `<MAC>@<viana_id>` and ask once more.
    pub async fn register(
        &self,
        our_viana_id: &str,
        our_cert: &str,
        auth_id: Option<&str>,
    ) -> reqwest::Result<RegisterResponse> {
        let mut data = json!({ "vianaID": our_viana_id, "cert": our_cert });
        if let Some(aid) = auth_id {
            data["authVersion"] = json!(1);
            data["authID"] = json!(aid);
        }
        let mut answer = self.call(&self.synthetic_mac, 108, data.clone()).await?;
        if result_of(&answer) == RESULT_PENDING {
            warn!("CGI 108 is still pending; asking again with our viana_id in sipnum");
            let sipnum = format!("{}@{our_viana_id}", self.synthetic_mac);
            answer = self.call(&sipnum, 108, data).await?;
        }
        Ok(serde_json::from_value(answer).unwrap_or_default())
    }

    async fn ask(
        &self,
        our_viana_id: &str,
        code: u32,
        data: Option<serde_json::Value>,
    ) -> Result<serde_json::Value, CgiError> {
        let sipnum = format!("{}@{our_viana_id}", self.synthetic_mac);
        let answer = self.call(&sipnum, code, data).await?;
        // An answer without a result must not pass for a success.
        match answer.get("result").and_then(|r| r.as_i64()).map(|r| r as i32) {
            Some(0) => Ok(answer),
            Some(RESULT_BUSY) => Err(CgiError::Busy),
            Some(result) => Err(CgiError::Refused { code, result }),
            None => Err(CgiError::Unexpected(code)),
        }
    }

    /// The current arm mode. `time` is the local time as `YYYY-MM-DD HH:MM:SS`.
    pub async fn arm_mode(
        &self,
        our_viana_id: &str,
        time: &str,
        offset_utc_minutes: i32,
    ) -> Result<ArmMode, CgiError> {
        let data = json!({
            "dataInterfaceVer": DATA_INTERFACE_VER,
            "offsetUTC": offset_utc_minutes,
            "time": time,
        });
        let answer = self.ask(our_viana_id, REQUEST_HOME_INFO, Some(data)).await?;
        answer["data"]["data201"]["armMode"]
            .as_i64()
            .and_then(ArmMode::from_wire)
            .ok_or(CgiError::Unexpected(REQUEST_HOME_INFO))
    }

    pub async fn set_arm_mode(&self, our_viana_id: &str, mode: ArmMode) -> Result<(), CgiError> {
        let started = std::time::Instant::now();
        let mut attempt = 1;
        loop {
            let data = json!({ "armMode": mode as i32 });
            match self.ask(our_viana_id, REQUEST_SET_ARM_MODE, Some(data)).await {
                Ok(_) => return Ok(()),
                Err(e) if attempt >= SET_ARM_ATTEMPTS || started.elapsed() >= SET_ARM_LIMIT => {
                    return Err(e);
                }
                Err(e) => warn!("arm mode not set (attempt {attempt}): {e}"),
            }
            attempt += 1;
            tokio::time::sleep(Duration::from_secs(1)).await;
        }
    }

    /// The registered window and door sensors. The base hands the list out only
    /// inside a settings session, which must be closed again in any case: do not
    /// drop this future half way.
    pub async fn window_sensors(&self, our_viana_id: &str) -> Result<Vec<WindowSensor>, CgiError> {
        let session = Some(json!({ "kindSetup": 1 }));
        let list = match self.ask(our_viana_id, REQUEST_SETUP_START, session.clone()).await {
            Ok(_) => self.ask(our_viana_id, REQUEST_SENSOR_LIST, None).await,
            // Somebody else's session: not ours to close.
            Err(CgiError::Busy) => return Err(CgiError::Busy),
            // It may have started all the same.
            Err(e) => Err(e),
        };
        if let Err(e) = self.ask(our_viana_id, REQUEST_SETUP_END, session).await {
            warn!("the settings session was not closed: {e}");
        }
        let list = list?;
        let sensors = list["data"]["sensors"]
            .as_array()
            .ok_or(CgiError::Unexpected(REQUEST_SENSOR_LIST))?;
        Ok(sensors.iter().filter_map(WindowSensor::from_wire).collect())
    }
}

#[derive(Debug, thiserror::Error)]
pub enum CgiError {
    #[error("the base is busy")]
    Busy,
    #[error("the base refused request {code} (result={result})")]
    Refused { code: u32, result: i32 },
    #[error("unexpected answer to request {0}")]
    Unexpected(u32),
    #[error("http: {0}")]
    Http(#[from] reqwest::Error),
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ArmMode {
    Disarmed = 0,
    Home = 1,
    Away = 2,
}

impl ArmMode {
    fn from_wire(mode: i64) -> Option<Self> {
        [Self::Disarmed, Self::Home, Self::Away].into_iter().find(|m| *m as i64 == mode)
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct WindowSensor {
    pub number: i64,
    pub name: String,
    pub open: bool,
}

impl WindowSensor {
    fn from_wire(sensor: &serde_json::Value) -> Option<Self> {
        if sensor["deviceKind"].as_i64()? != KIND_WINDOW_SENSOR {
            return None;
        }
        Some(Self {
            number: sensor["deviceNo"].as_i64()?,
            name: sensor["deviceName"].as_str().unwrap_or_default().to_string(),
            open: sensor["deviceStatus"].as_i64()? == 1,
        })
    }
}

fn result_of(value: &serde_json::Value) -> i32 {
    value.get("result").and_then(|r| r.as_i64()).unwrap_or(0) as i32
}

/// Response shape for 107. The base reports `result=0` on success; non-zero
/// codes likely encode "wrong password" / "locked out". Other fields are
/// best-effort — capture didn't pin the schema fully.
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct LoginResponse {
    #[serde(default)]
    pub result: i32,
    #[serde(flatten)]
    pub extra: serde_json::Map<String, serde_json::Value>,
}

/// Response shape for 108. Returns the **base's** identity so the bridge
/// can persist it (this is the load-bearing field).
///
/// The official app parses `data.vianaID` / `data.cert` — i.e. the base
/// nests its reply under `data`. Older/different firmwares may put the
/// fields at the top level, so the accessors fall through both.
#[derive(Debug, Clone, Default, Serialize, Deserialize)]
pub struct RegisterResponse {
    #[serde(default)]
    pub result: i32,
    #[serde(default)]
    pub data: serde_json::Value,
    #[serde(default, rename = "vianaID")]
    pub base_viana_id_top: Option<String>,
    #[serde(default)]
    pub cert_top: Option<String>,
    #[serde(flatten)]
    pub extra: serde_json::Map<String, serde_json::Value>,
}

impl RegisterResponse {
    /// 16-digit decimal viana_id of the BASE. Looks at `data.vianaID`
    /// first, falls back to top-level `vianaID`.
    pub fn base_viana_id(&self) -> Option<String> {
        self.data
            .get("vianaID")
            .and_then(|v| v.as_str())
            .map(str::to_owned)
            .or_else(|| self.base_viana_id_top.clone())
    }

    /// Base's TLS certificate. Same fallback order as `base_viana_id`.
    pub fn cert(&self) -> Option<String> {
        self.data
            .get("cert")
            .and_then(|v| v.as_str())
            .map(str::to_owned)
            .or_else(|| self.cert_top.clone())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::{Arc, Mutex};
    use tokio::io::{AsyncReadExt, AsyncWriteExt};

    /// A base that answers each POST with the next canned body, and records
    /// what it was asked as `(path, body)`.
    async fn base(
        answers: Vec<serde_json::Value>,
    ) -> (LocalCgiClient, Arc<Mutex<Vec<(String, String)>>>) {
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let origin = format!("http://{}", listener.local_addr().unwrap());
        let seen = Arc::new(Mutex::new(Vec::new()));
        let log = seen.clone();
        tokio::spawn(async move {
            for answer in answers {
                let (mut sock, _) = listener.accept().await.unwrap();
                let (mut raw, mut buf) = (Vec::new(), [0u8; 4096]);
                let (head, body) = loop {
                    let n = sock.read(&mut buf).await.unwrap();
                    assert!(n > 0, "request cut short");
                    raw.extend_from_slice(&buf[..n]);
                    let text = String::from_utf8_lossy(&raw).to_string();
                    let Some((head, body)) = text.split_once("\r\n\r\n") else { continue };
                    let want: usize = head
                        .lines()
                        .find_map(|l| l.to_lowercase().strip_prefix("content-length: ").map(|v| v.parse().unwrap()))
                        .unwrap();
                    if body.len() >= want {
                        break (head.to_string(), body.to_string());
                    }
                };
                let path = head.split(' ').nth(1).unwrap().to_string();
                log.lock().unwrap().push((path, body));
                let out = answer.to_string();
                let resp = format!(
                    "HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\nContent-Length: {}\r\n\r\n{out}",
                    out.len()
                );
                sock.write_all(resp.as_bytes()).await.unwrap();
            }
        });
        let client = LocalCgiClient {
            origin,
            synthetic_mac: "aabbccddeeff".into(),
            http: reqwest::Client::new(),
        };
        (client, seen)
    }

    fn ack() -> serde_json::Value {
        json!({ "detail": "", "result": 0 })
    }
    fn pending() -> serde_json::Value {
        json!({ "result": 1 })
    }

    #[tokio::test]
    async fn wrong_password_shows_up_only_in_the_confirm() {
        let (c, seen) = base(vec![ack(), json!({ "result": 2 })]).await;
        assert_eq!(c.login("pw").await.unwrap().result, 2);
        let seen = seen.lock().unwrap();
        assert_eq!(seen[0].0, "/cgi-bin/devm_request.cgi");
        assert!(seen[0].1.contains("loginPassword"));
        assert_eq!(seen[1].0, "/cgi-bin/devm_confirm_result.cgi");
        assert!(!seen[1].1.contains("data") && !seen[1].1.contains("loginPassword"));
    }

    #[tokio::test]
    async fn register_polls_until_the_base_id_arrives() {
        let done = json!({ "result": 0, "data": { "vianaID": "0000000000000001", "cert": "C" } });
        let (c, seen) = base(vec![ack(), pending(), done]).await;
        let r = c.register("0000000000000002", "cert", Some("0000000000000002")).await.unwrap();
        assert_eq!(r.base_viana_id().as_deref(), Some("0000000000000001"));
        assert_eq!(r.cert().as_deref(), Some("C"));
        assert!(seen.lock().unwrap().iter().all(|(_, b)| b.starts_with("sipnum=aabbccddeeff&request=")));
    }

    #[tokio::test]
    async fn register_signs_with_our_id_when_the_base_never_finishes() {
        let mut answers = vec![ack()];
        answers.extend((0..=CONFIRM_WAITS_MS.len()).map(|_| pending()));
        answers.push(ack());
        answers.push(json!({ "result": 0, "data": { "vianaID": "0000000000000001" } }));
        let (c, seen) = base(answers).await;
        let r = c.register("0000000000000002", "cert", None).await.unwrap();
        assert_eq!(r.base_viana_id().as_deref(), Some("0000000000000001"));
        assert!(seen.lock().unwrap().last().unwrap().1.starts_with("sipnum=aabbccddeeff@0000000000000002&"));
    }

    const US: &str = "0000000000000002";

    fn codes(seen: &Mutex<Vec<(String, String)>>) -> Vec<(String, u64)> {
        let asked = seen.lock().unwrap();
        asked
            .iter()
            .map(|(path, body)| {
                let request: serde_json::Value =
                    serde_json::from_str(body.split_once("&request=").unwrap().1).unwrap();
                (path.rsplit('_').next().unwrap().to_string(), request["request"].as_u64().unwrap())
            })
            .collect()
    }

    #[tokio::test]
    async fn arm_mode_is_read_and_set_as_our_handset() {
        let info = json!({ "result": 0, "data": { "data201": { "armMode": 2 } } });
        let (c, seen) = base(vec![ack(), pending(), info, ack(), ack()]).await;
        assert_eq!(c.arm_mode(US, "2027-01-01 12:00:00", 540).await.unwrap(), ArmMode::Away);
        c.set_arm_mode(US, ArmMode::Home).await.unwrap();
        let seen = seen.lock().unwrap();
        assert!(seen.iter().all(|(_, b)| b.starts_with("sipnum=aabbccddeeff@0000000000000002&")));
        assert!(seen[0].1.contains("\"offsetUTC\": 540"));
        assert!(seen[3].1.contains("\"armMode\": 1"));
    }

    #[tokio::test]
    async fn a_busy_base_and_an_unknown_mode_are_errors() {
        let odd = json!({ "result": 0, "data": { "data201": { "armMode": 9 } } });
        let (c, _) = base(vec![json!({ "result": 100 }), ack(), odd]).await;
        assert!(matches!(c.arm_mode(US, "t", 540).await, Err(CgiError::Busy)));
        assert!(matches!(c.arm_mode(US, "t", 540).await, Err(CgiError::Unexpected(105))));
    }

    #[tokio::test]
    async fn an_answer_without_a_result_is_not_a_success() {
        let (c, _) = base(vec![ack(), json!({ "detail": "" })]).await;
        assert!(matches!(c.ask(US, 202, None).await, Err(CgiError::Unexpected(202))));
    }

    #[tokio::test]
    async fn a_session_that_may_have_started_is_closed_but_not_someone_elses() {
        let (c, seen) = base(vec![ack(), json!({ "result": 7 }), ack(), ack(), json!({ "result": 100 })]).await;
        assert!(c.window_sensors(US).await.is_err());
        assert!(matches!(c.window_sensors(US).await, Err(CgiError::Busy)));
        let asked: Vec<u64> =
            codes(&seen).into_iter().filter(|(p, _)| p == "request.cgi").map(|(_, c)| c).collect();
        assert_eq!(asked, [5, 6, 5]);
    }

    #[tokio::test]
    async fn the_settings_session_is_closed_even_when_the_list_fails() {
        let list = json!({ "result": 0, "data": { "sensors": [
            { "deviceKind": 4, "deviceNo": 71, "deviceName": "window", "deviceStatus": 1 },
            { "deviceKind": 2, "deviceNo": 1, "deviceName": "camera", "deviceStatus": 0 },
        ] } });
        let refused = json!({ "result": 7 });
        let (c, seen) =
            base(vec![ack(), ack(), ack(), list, ack(), ack(), ack(), ack(), refused, ack(), ack()]).await;
        let sensors = c.window_sensors(US).await.unwrap();
        assert_eq!(sensors, [WindowSensor { number: 71, name: "window".into(), open: true }]);
        assert!(matches!(
            c.window_sensors(US).await,
            Err(CgiError::Refused { code: 402, result: 7 })
        ));
        let asked: Vec<u64> =
            codes(&seen).into_iter().filter(|(p, _)| p == "request.cgi").map(|(_, c)| c).collect();
        assert_eq!(asked, [5, 402, 6, 5, 402, 6]);
    }
}
