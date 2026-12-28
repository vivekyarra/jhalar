"""Create a portable release ZIP from this source checkout, no secrets/caches."""
from __future__ import annotations
import hashlib
import json
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
RELEASE=ROOT/"release"
DIRECTORIES=("jhalar","tests","web","data","evidence","results","tools","examples","scripts")
ROOT_FILES=("README.md","ONE_PAGE.md","JHALAR_ONE_PAGE.pdf","DEMO_SCRIPT.md","AI_LOG.md",
            "ARCHITECTURE.md",
            "requirements.txt","pyproject.toml","RUN_DEMO.cmd","RUN_TESTS.cmd",".gitignore")
SKIP={"__pycache__",".pytest_cache",".git",".venv","node_modules","tmp"}
EXTENSIONS={".py",".js",".html",".css",".json",".md",".txt",".pdf",".png",".mp4",".webm",".cmd",".toml"}
def main():
    files=[]
    for name in ROOT_FILES:
        p=ROOT/name
        if p.is_file(): files.append(p)
    for folder in DIRECTORIES:
        base=ROOT/folder
        if not base.exists(): continue
        for p in sorted(base.rglob("*")):
            if not p.is_file() or p.is_symlink(): continue
            if p.name in {"benchmark_prefinal.json","benchmark_frozen_sources_before.json","record_demo.py","make_one_page.py","one_page_preview.png"}: continue
            if p.name.startswith("VIDEO_") and p.name not in {"VIDEO_READER_FAULT.png","VIDEO_APPEAL_FINAL.png"}: continue
            rel=p.relative_to(ROOT)
            if any(part in SKIP for part in rel.parts) or p.suffix.lower() not in EXTENSIONS: continue
            if p.stat().st_size>100_000_000: raise ValueError(f"Unexpected large asset: {rel}")
            if not p.resolve().is_relative_to(ROOT.resolve()): raise ValueError(f"Outside project: {rel}")
            files.append(p)
    for required in ("jhalar/server.py","jhalar/network.py","jhalar/identity.py","jhalar/domain.py",
                     "web/index.html","web/app.js","web/styles.css","evidence/benchmark.json",
                     "data/recorded_replies.json","ONE_PAGE.md","README.md"):
        if ROOT/required not in files: raise ValueError("Missing release file: "+required)
    RELEASE.mkdir(exist_ok=True)
    archive=RELEASE/"JHALAR_SUBMISSION.zip"
    manifest={"schema":"jhalar-release-v1","files":[]}
    with zipfile.ZipFile(archive,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=5) as z:
        for p in sorted(set(files)):
            rel=p.relative_to(ROOT).as_posix()
            data=p.read_bytes()
            manifest["files"].append({"path":rel,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest()})
            z.writestr("JHALAR/"+rel,data,compress_type=zipfile.ZIP_STORED if p.suffix in {".mp4",".webm",".png"} else zipfile.ZIP_DEFLATED)
        z.writestr("JHALAR/RELEASE_MANIFEST.json",json.dumps(manifest,indent=2)+"\n")
    with zipfile.ZipFile(archive) as z:
        if z.testzip() is not None: raise ValueError("Corrupt zip")
        for row in manifest["files"]:
            assert hashlib.sha256(z.read("JHALAR/"+row["path"])).hexdigest()==row["sha256"]
    sha=hashlib.sha256(archive.read_bytes()).hexdigest()
    (RELEASE/"SHA256SUMS.txt").write_text(f"{sha}  {archive.name}\n",encoding="ascii")
    (RELEASE/"RELEASE_MANIFEST.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print(f"{archive}: {len(manifest['files'])} verified files, {archive.stat().st_size:,} bytes\nSHA256 {sha}")
if __name__=="__main__": main()

