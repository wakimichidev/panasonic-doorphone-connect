//! Optional recording of the picture that arrives while the bell rings.
//!
//! It only copies frames the ring preview already receives, so nothing extra
//! is sent to the base. The preview carries no audio. Off unless
//! `VIANA_RECORD_DIR` is set.

use std::path::{Path, PathBuf};
use std::process::Stdio;
use std::sync::Arc;

use anyhow::{Context, Result, bail};
use tokio::io::AsyncWriteExt;
use tokio::process::Command;
use tokio::sync::{broadcast, oneshot};
use tracing::{info, warn};

const DEFAULT_KEEP: usize = 30;

#[derive(Debug, Clone)]
pub struct RingRecorder {
    dir: PathBuf,
    keep: usize,
}

/// Ends the recording when dropped.
pub struct Recording {
    _stop: oneshot::Sender<()>,
}

impl RingRecorder {
    pub fn from_env() -> Option<Self> {
        let dir = std::env::var_os("VIANA_RECORD_DIR").filter(|d| !d.is_empty())?;
        let keep = std::env::var("VIANA_RECORD_KEEP").ok().and_then(|k| k.parse().ok());
        Some(Self { dir: dir.into(), keep: keep.unwrap_or(DEFAULT_KEEP).max(1) })
    }

    /// Record until the returned value is dropped. Failures are only logged:
    /// a full disk must never disturb the ring itself.
    pub fn start(self, video: broadcast::Receiver<Arc<Vec<u8>>>, door: u32) -> Recording {
        let (stop_tx, stop_rx) = oneshot::channel();
        tokio::spawn(async move {
            match self.record(video, door, stop_rx).await {
                Ok(path) => info!(file = %path.display(), "ring recorded"),
                Err(e) => warn!("ring not recorded: {e:#}"),
            }
        });
        Recording { _stop: stop_tx }
    }

    async fn record(
        &self,
        mut video: broadcast::Receiver<Arc<Vec<u8>>>,
        door: u32,
        mut stop: oneshot::Receiver<()>,
    ) -> Result<PathBuf> {
        tokio::fs::create_dir_all(&self.dir).await.context("create the folder")?;
        let stem = format!("ring_{}_door{door}", local_time().await?);
        let part = self.dir.join(format!("{stem}.part"));
        // The stream has no timing of its own: stamp frames as they arrive.
        let mut ffmpeg = Command::new("ffmpeg")
            .args(["-hide_banner", "-loglevel", "error", "-y"])
            .args(["-use_wallclock_as_timestamps", "1", "-f", "h264", "-i", "pipe:0"])
            .args(["-an", "-c:v", "copy", "-movflags", "+faststart", "-f", "mp4"])
            .arg(&part)
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .kill_on_drop(true)
            .spawn()
            .context("start ffmpeg")?;
        let mut stdin = ffmpeg.stdin.take().context("ffmpeg stdin")?;
        loop {
            let frame = tokio::select! {
                _ = &mut stop => break,
                frame = video.recv() => frame,
            };
            match frame {
                Ok(frame) => {
                    if stdin.write_all(&frame).await.is_err() {
                        break;
                    }
                }
                Err(broadcast::error::RecvError::Lagged(_)) => continue,
                Err(broadcast::error::RecvError::Closed) => break,
            }
        }
        drop(stdin);
        let status = ffmpeg.wait().await?;
        let size = tokio::fs::metadata(&part).await.map(|m| m.len()).unwrap_or(0);
        if !status.success() || size == 0 {
            let _ = tokio::fs::remove_file(&part).await;
            bail!("no usable video ({status})");
        }
        let clip = self.dir.join(format!("{stem}.mp4"));
        tokio::fs::rename(&part, &clip).await?;
        still(&clip, &self.dir.join(format!("{stem}.jpg"))).await;
        prune(&self.dir, self.keep).await?;
        Ok(clip)
    }
}

/// A picture from one second in, when the visitor is usually in view, or the
/// first one of a very short clip.
async fn still(clip: &Path, out: &Path) {
    for at in ["1", "0"] {
        let _ = Command::new("ffmpeg")
            .args(["-hide_banner", "-loglevel", "error", "-y", "-ss", at, "-i"])
            .arg(clip)
            .args(["-frames:v", "1", "-q:v", "3"])
            .arg(out)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .await;
        if tokio::fs::metadata(out).await.is_ok_and(|m| m.len() > 0) {
            return;
        }
    }
    warn!("no still for {}", clip.display());
}

/// Local time for the file name; the Supervisor sets TZ.
async fn local_time() -> Result<String> {
    let out = Command::new("date").arg("+%Y%m%d_%H%M%S").output().await.context("date")?;
    Ok(String::from_utf8_lossy(&out.stdout).trim().to_string())
}

/// `ring_20270101_093000_door3.mp4` → `ring_20270101_093000_door3`.
fn clip_stem(name: &str) -> Option<&str> {
    let stem = name.strip_suffix(".mp4").or_else(|| name.strip_suffix(".jpg"))?;
    let (date, rest) = stem.strip_prefix("ring_")?.split_once('_')?;
    let (time, door) = rest.split_once("_door")?;
    let digits = |s: &str, n: usize| s.len() == n && s.bytes().all(|b| b.is_ascii_digit());
    (digits(date, 8) && digits(time, 6) && digits(door, 1)).then_some(stem)
}

/// Keep the newest `keep` clips. Only files we named are ever removed.
async fn prune(dir: &Path, keep: usize) -> Result<()> {
    let mut files = Vec::new();
    let mut entries = tokio::fs::read_dir(dir).await?;
    while let Some(entry) = entries.next_entry().await? {
        let name = entry.file_name().to_string_lossy().into_owned();
        if let Some(stem) = clip_stem(&name) {
            files.push((stem.to_string(), entry.path()));
        }
    }
    let mut stems: Vec<&String> = files.iter().map(|(stem, _)| stem).collect();
    stems.sort();
    stems.dedup();
    let old: Vec<&String> = stems.iter().rev().skip(keep).copied().collect();
    for (stem, path) in &files {
        if old.contains(&stem) {
            tokio::fs::remove_file(path).await?;
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Duration;

    fn temp_dir() -> PathBuf {
        let dir = std::env::temp_dir().join(format!("viana-rec-{}", uuid::Uuid::new_v4()));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[tokio::test]
    async fn pruning_keeps_the_newest_and_leaves_other_files_alone() {
        let dir = temp_dir();
        for n in 1..=4 {
            for ext in ["mp4", "jpg"] {
                std::fs::write(dir.join(format!("ring_2027010{n}_093000_door1.{ext}")), "x").unwrap();
            }
        }
        for other in ["holiday.mp4", "ring_tone.mp4", "ring_20260101_0930_door1.mp4"] {
            std::fs::write(dir.join(other), "x").unwrap();
        }
        prune(&dir, 2).await.unwrap();
        let mut left: Vec<String> = std::fs::read_dir(&dir)
            .unwrap()
            .map(|e| e.unwrap().file_name().into_string().unwrap())
            .collect();
        left.sort();
        assert_eq!(
            left,
            [
                "holiday.mp4",
                "ring_20260101_0930_door1.mp4",
                "ring_20270103_093000_door1.jpg",
                "ring_20270103_093000_door1.mp4",
                "ring_20270104_093000_door1.jpg",
                "ring_20270104_093000_door1.mp4",
                "ring_tone.mp4",
            ]
        );
    }

    /// Needs ffmpeg with libx264: `cargo test -- --ignored`.
    #[tokio::test]
    #[ignore]
    async fn a_ring_becomes_a_clip_of_the_right_length() {
        let dir = temp_dir();
        let made = Command::new("ffmpeg")
            .args(["-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=800x480:rate=15"])
            .args(["-t", "4", "-c:v", "libx264", "-tune", "zerolatency", "-g", "15"])
            .args(["-x264-params", "slices=1:aud=1:repeat-headers=1", "-f", "h264", "pipe:1"])
            .output()
            .await
            .unwrap();
        // One chunk per picture, cut at the access unit delimiters.
        let aud = [0u8, 0, 0, 1, 9];
        let starts: Vec<usize> =
            (0..made.stdout.len() - 5).filter(|&i| made.stdout[i..i + 5] == aud).collect();
        assert_eq!(starts.len(), 60);
        let (tx, _) = broadcast::channel(256);
        let rec = RingRecorder { dir: dir.join("new"), keep: 3 };
        let recording = rec.start(tx.subscribe(), 3);
        for (n, &from) in starts.iter().enumerate() {
            let to = starts.get(n + 1).copied().unwrap_or(made.stdout.len());
            let _ = tx.send(Arc::new(made.stdout[from..to].to_vec()));
            tokio::time::sleep(Duration::from_millis(66)).await;
        }
        drop(recording);
        tokio::time::sleep(Duration::from_secs(3)).await;
        let mut names: Vec<PathBuf> =
            std::fs::read_dir(dir.join("new")).unwrap().map(|e| e.unwrap().path()).collect();
        names.sort();
        assert_eq!(names.len(), 2, "{names:?}");
        assert!(std::fs::metadata(&names[0]).unwrap().len() > 1000, "still");
        let probe = Command::new("ffprobe")
            .args(["-v", "error", "-count_frames", "-select_streams", "v"])
            .args(["-show_entries", "stream=nb_read_frames,width:format=duration", "-of", "csv=p=0"])
            .arg(&names[1])
            .output()
            .await
            .unwrap();
        let text = String::from_utf8_lossy(&probe.stdout).replace('\n', ",");
        println!("probe: {text}");
        let v: Vec<f64> = text.split(',').filter_map(|s| s.trim().parse().ok()).collect();
        assert_eq!(v[0], 800.0);
        assert!(v[1] >= 57.0, "frames {text}");
        assert!((3.3..5.0).contains(&v[2]), "duration {text}");
    }
}
