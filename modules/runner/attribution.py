"""Join the independently measured slot, reservation and repository job identities."""


def attribute(observer, resource, job, title):
    unknown = {"state": "unverified association"}
    active = observer["ActiveState"] == "active"
    if resource is None:
        return unknown if active else {"state": "idle"}
    if active and observer["resource_id"] != resource["id"]:
        return unknown
    if (
        not job
        or not title
        or (
            job["id"] != resource["requested_job"]
            or job["run_id"] != resource["details"]["run_id"]
        )
    ):
        return unknown
    phase = resource["phase"]
    if phase == "reserved" and not active and job["status"] == "queued":
        return {"state": "reserved", "job": title}
    if (job["runner_id"], job["runner_name"]) != (
        resource["details"]["runner_id"],
        resource["runner_name"],
    ):
        return unknown
    if active and phase == "assigned" and job["status"] == "in_progress":
        return {"state": "assigned", "job": title}
    if (
        not active
        and phase == "destroyed"
        and (
            job["status"] == "completed"
            and job["conclusion"] == resource["details"]["conclusion"]
        )
    ):
        return {"state": "completed", "job": title, "conclusion": job["conclusion"]}
    if not active and phase == "assigned":
        return {"state": "reserved", "job": title}
    return unknown
