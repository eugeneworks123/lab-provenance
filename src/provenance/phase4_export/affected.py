# ==================================================================
#  PHASE 4 - EXPORT, REVERSE QUERY, COMMAND LINE (weeks 10-12)
# ==================================================================
"""Forward traversal: which results depend on this file?"""


def affected_by(conn, artifact_id):
    """Read-only. Lists everything derived from artifact_id, directly or not."""
    if conn.execute("SELECT 1 FROM artifact WHERE artifact_id = ?",
                    (artifact_id,)).fetchone() is None:
        return {"source_id": artifact_id, "status": "NOT_FOUND"}
    seen, queue = {artifact_id}, [artifact_id]
    while queue:
        current = queue.pop(0)
        for (child,) in conn.execute(
                "SELECT o.artifact_id FROM step_inputs i"
                " JOIN step_outputs o ON o.step_id = i.step_id"
                " WHERE i.artifact_id = ?", (current,)):
            if child not in seen:  # shared children and cycles are visited once
                seen.add(child)
                queue.append(child)
    newer = [r[0] for r in conn.execute(
        "SELECT artifact_id FROM artifact WHERE supersedes = ? ORDER BY artifact_id",
        (artifact_id,))]
    return {"source_id": artifact_id, "status": "FOUND", "superseded_by": newer,
            "downstream": sorted(seen - {artifact_id}),
            "review_required": sorted(seen - {artifact_id}) if newer else []}
