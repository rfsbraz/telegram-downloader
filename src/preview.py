"""Report for `python -m src.main --preview`."""


def build_report(files: list[dict], summary: dict, rejected: int = 0) -> dict:
    """Wrap the per-file preview entries with totals.

    A source that failed during the scan makes the preview incomplete, so the
    report is not ok then, although the files found are still listed. Sources
    that startup dropped as inaccessible (rejected) count as failed too.
    """
    downloads = [f for f in files if f["action"] == "download"]
    checked = summary.get("sources_checked", 0) + rejected
    failed = summary.get("sources_failed", 0) + rejected
    report = {
        "ok": failed == 0,
        "dry_run": True,
        "summary": {
            "sources_checked": checked,
            "sources_failed": failed,
            "would_download": len(downloads),
            "would_skip": len(files) - len(downloads),
            "bytes_to_download": sum(f["size"] for f in downloads),
        },
        "files": files,
    }
    if failed:
        report["error"] = f"{failed} of {checked} source(s) failed, see the log"
    return report
