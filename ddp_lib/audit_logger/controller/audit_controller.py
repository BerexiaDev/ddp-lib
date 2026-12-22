from flask_restx import Resource
from flask import request


from ddp_lib.audit_logger.service.audit_service import get_audit_logs_paginated
from ddp_lib.auth.decorator import token_required
from ddp_lib.dto import AuditDto
from ddp_lib.enums import AppModuleEnum, UserActionEnum
from ddp_lib.permission_utils import get_allowed_roles_for
from ddp_lib.reqparse import get_default_paginated_request_parse

api = AuditDto.api
audit_pagination = AuditDto.audit_pagination
read_roles = get_allowed_roles_for(AppModuleEnum.AUDIT_LOG, UserActionEnum.READ)


@api.route("/search")
class AuditSearch(Resource):
    @token_required(read_roles)
    @api.doc("Get Audit logs")
    @api.marshal_list_with(audit_pagination, skip_none=True)
    @api.response(200, "Audit log successfully retrieved paginated.")
    def post(self):
        parser = get_default_paginated_request_parse()
        parser.remove_argument("search_value")
        args = parser.parse_args()
        return get_audit_logs_paginated(args, request.json)
