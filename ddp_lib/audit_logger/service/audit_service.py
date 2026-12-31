from ddp_lib.audit_logger.models.audit_trail import AuditTrail
from ddp_lib.audit_logger.utils import redact_secrets
from ddp_lib.decorators import catch_exceptions
from ddp_lib.paginator import Paginator
from ddp_lib.filters import InvalidFilterError, build_filters


@catch_exceptions
def get_audit_logs_paginated(args, data):
    if not isinstance(data, dict):
        return {"status": "fail", "message": "Audit search requires an object."}, 400
    try:
        query = build_filters(data.get("filters", []))
    except InvalidFilterError as error:
        return {"status": "fail", "message": str(error)}, 400

    if "action" not in query:
        query["action"] = {"$ne": "RETRIEVE"}

    page = args.get("page")
    per_page = args.get("size")
    sort_by = args.get("sort_key", "id")
    sort_order = args.get("sort_order", -1)

    collection = AuditTrail().db()
    skip = max((page - 1) * per_page, 0)
    
    
    if "action" not in query:
        query["action"] = {"$ne": "RETRIEVE"}
    
    total = AuditTrail.count(query)
    if skip >= total:
        skip = max(total - per_page, 0)
            
    total_items = collection.aggregate(
        [
            {"$match": query},
            {"$sort": {sort_by: sort_order}},
            {"$skip": skip},
            {"$limit": per_page},
        ]
    )

    # Entries written before 0.3.3 may still hold secrets.
    data = [
        AuditTrail(**{
            **entity,
            "old_value": redact_secrets(entity.get("old_value")),
            "new_value": redact_secrets(entity.get("new_value")),
        })
        for entity in total_items
    ]
    return Paginator(data, page, per_page, total)
