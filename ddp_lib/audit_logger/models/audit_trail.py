from ddp_lib.document import Document


class AuditTrail(Document):
    __TABLE__ = "audit_trails"
    SETS_AUDIT_TABLE = False

    _id = None
    collection = None
    action = None
    endpoint = None
    user = None
    old_value = None
    new_value = None
    created_on = None
