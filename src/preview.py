"""Report for `python -m src.main --preview`."""


def build_report(files: list[dict], summary: dict) -> dict:
    """Wrap the per-file preview entries with totals."""
    downloads = [f for f in files if f["action"] == "download"]
    return {
        "ok": True,
        "dry_run": True,
        "summary": {
            "sources_checked": summary.get("sources_checked", 0),
            "sources_failed": summary.get("sources_failed", 0),
            "would_download": len(downloads),
            "would_skip": len(files) - len(downloads),
            "bytes_to_download": sum(f["size"] for f in downloads),
        },
        "files": files,
    }
