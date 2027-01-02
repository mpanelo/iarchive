//! Private adapter for freshly generated, local evaluation directories only.
use rustic_backend::BackendOptions;
use rustic_core::{
    BackupOptions, CheckOptions, ConfigOptions, Credentials, KeyOptions, PathList, Repository,
    RepositoryOptions, SnapshotOptions, last_modified_node, repofile::SnapshotFile,
};
use std::{env, error::Error, fs, io::Write, path::Path};

type Result<T> = std::result::Result<T, Box<dyn Error>>;

fn pick(snaps: &[SnapshotFile], tag: &str) -> Result<SnapshotFile> {
    let mut matches = snaps.iter().filter(|s| s.tags.contains(tag));
    let snap = matches.next().ok_or("missing snapshot")?;
    if matches.next().is_some() {
        return Err("ambiguous snapshot".into());
    }
    Ok(snap.clone())
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [action, name, tag, rest @ ..] = args.as_slice() else {
        return Err("run the synthetic evaluation harness".into());
    };
    if !matches!(name.as_str(), "primary" | "secondary")
        || fs::read_to_string("fixture")? != "synthetic-only"
    {
        return Err("invalid evaluation directory".into());
    }
    let opts = RepositoryOptions::default().no_cache(true);
    let backend = |name: &str| BackendOptions::default().repository(name).to_backends();
    let credentials = |name: &str| -> Result<_> {
        Ok(Credentials::Password(fs::read_to_string(format!(
            "{name}.key"
        ))?))
    };
    let repo = Repository::new(&opts, &backend(name)?)?;
    if action == "init" {
        repo.init(
            &credentials(name)?,
            &KeyOptions::default(),
            &ConfigOptions::default(),
        )?;
        return Ok(());
    }
    let repo = repo.open(&credentials(name)?)?;
    if action == "check" {
        let results = repo.check(CheckOptions::default().read_data(true))?;
        results.is_ok()?;
        if !results.0.is_empty() {
            return Err(format!("check findings: {:?}", results.0).into());
        }
        return Ok(());
    }
    let repo = repo.to_indexed()?;
    let snaps = repo.get_all_snapshots()?;
    let new = || SnapshotOptions::default().add_tags(tag)?.to_snapshot();
    match action.as_str() {
        "backup" => {
            let source = PathList::from_string("batch")?.sanitize()?;
            repo.backup(&BackupOptions::default(), &source, new()?)?;
        }
        "merge" => {
            let sources = rest
                .iter()
                .map(|t| pick(&snaps, t))
                .collect::<Result<Vec<_>>>()?;
            repo.merge_snapshots(&sources, &last_modified_node, new()?)?;
        }
        "copy" => {
            let dst = Repository::new(&opts, &backend("secondary")?)?
                .open(&credentials("secondary")?)?
                .to_indexed_ids()?;
            if dst
                .get_all_snapshots()?
                .iter()
                .any(|s| s.tags.contains(tag))
            {
                return Err("destination tag already exists".into());
            }
            repo.copy(&dst, &[pick(&snaps, tag)?])?;
        }
        "read" => {
            let snap = pick(&snaps, tag)?;
            for key in fs::read_to_string("request")?.lines() {
                if key != "manifest.json"
                    && !(key.len() == 64 && key.bytes().all(|b| b.is_ascii_hexdigit()))
                {
                    return Err("invalid fixture key".into());
                }
                let node = repo.node_from_path(snap.tree, &Path::new("batch").join(key))?;
                if !node.is_file() {
                    return Err("expected regular file".into());
                }
                let file = repo.open_file(&node)?;
                let mut out = fs::File::create_new(Path::new("output").join(key))?;
                let mut offset = 0;
                loop {
                    let bytes = repo.read_file_at(&file, offset, 65536)?;
                    if bytes.is_empty() {
                        break;
                    }
                    out.write_all(&bytes)?;
                    offset += bytes.len();
                }
            }
        }
        _ => return Err("unknown evaluation action".into()),
    }
    Ok(())
}
