import os
from flask import Blueprint, abort, render_template, send_file
from extensions import limiter

license_bp = Blueprint("licenses", __name__)

_REPO_ROOT = os.path.realpath(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_LICENSES_DIR = os.path.realpath(os.path.join(_REPO_ROOT, "licenses"))
_ALLOWED_EXTENSIONS = {".md", ".txt"}


@license_bp.route("/licenses", methods=["GET"])
@license_bp.route("/licenses/", methods=["GET"])
def licenses_index():
    """Public third-party licenses, notices, and corresponding-source index."""
    return render_template("licenses.html")


@license_bp.route("/licenses/<path:filename>", methods=["GET"])
@limiter.limit("300 per minute")
def licenses_file(filename: str):
    """Serves allowlisted plain-text/Markdown license and notice files from licenses/."""
    if not filename or "\x00" in filename or "\\" in filename:
        abort(404)
    rel_norm = os.path.normpath(filename)
    if rel_norm.startswith("..") or os.path.isabs(rel_norm):
        abort(404)
    ext = os.path.splitext(rel_norm)[1].lower()
    if ext not in _ALLOWED_EXTENSIONS:
        abort(404)
    candidate = os.path.realpath(os.path.join(_LICENSES_DIR, rel_norm))
    if os.path.commonpath([_LICENSES_DIR, candidate]) != _LICENSES_DIR:
        abort(404)
    if not os.path.isfile(candidate):
        abort(404)
    return send_file(
        candidate,
        mimetype="text/plain; charset=utf-8",
        as_attachment=False,
        download_name=os.path.basename(candidate),
    )
