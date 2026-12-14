import json
from app.services.video_analysis_results import schema

REVISION = "04a07-v1"

def read_results(queue, student_id, session_id, videos):
    output = []
    with queue.transaction() as db:
        schema(db)
        for video in videos:
            row = db.execute("""SELECT j.status,j.attempts,l.sha256,r.payload
                FROM video_jobs j LEFT JOIN video_result_links l ON l.job_id=j.id
                LEFT JOIN video_results r ON r.student_id=j.student_id
                AND r.session_id=j.session_id AND r.revision=j.revision AND r.sha256=l.sha256
                WHERE j.student_id=? AND j.session_id=? AND j.revision=? AND j.video_id=?""",
                (student_id,session_id,REVISION,video.id)).fetchone()
            output.append({"video_id":video.id,"title":video.title,
                "status":row["status"] if row else "not queued",
                "attempts":row["attempts"] if row else 0,
                "result":json.loads(row["payload"]) if row and row["payload"] else None,
                "_digest":row["sha256"] if row else None})
    for item in output:
        item["duplicates"]=[other["title"] for other in output if item["_digest"]
            and other["_digest"]==item["_digest"] and other["video_id"]!=item["video_id"]]
    for item in output:
        del item["_digest"]
    return output
