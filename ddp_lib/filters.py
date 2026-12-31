import json
import re
from datetime import datetime

# A Mongo field path: names separated by dots. An operator ("$where") never matches.
_FIELD_CODE = re.compile(r"[A-Za-z_][\w-]*(\.[\w-]+)*")
_DATE_FORMATS = ("%Y-%m-%dT%H:%M:%S.%fZ", "%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%d")
_RANGE_OPERATORS = {"BEFORE": "$lt", "AFTER": "$gt", "LESS THAN": "$lt", "GREATER THAN": "$gt"}


class InvalidFilterError(ValueError):
    """The filters sent by the client cannot be turned into a query."""


def get_ids_by_name(collection, name_field, id_field, name_value):
    """
    Fetches the ID corresponding to a given name from a MongoDB collection.
    """
    results = collection.find(
        {name_field: {"$regex": f"{name_value.strip()}", "$options": "i"}},
        {id_field: 1},
    )

    if results:
        return [r[id_field] for r in results]


def build_filters(filters):
    """
    Converts the filters object into a MongoDB query. Every filter must match (AND),
    including several filters on the same field.

    :param filters: Array containing filter information.
    :return: MongoDB query as a dictionary.
    :raises InvalidFilterError: when a filter is malformed.
    """
    if filters is None:
        return {}
    if isinstance(filters, str):
        try:
            filters = json.loads(filters) if filters else []
        except ValueError as error:
            raise InvalidFilterError("Filters must be a JSON list.") from error

    if not isinstance(filters, (list, tuple)):
        raise InvalidFilterError("Filters must be a list.")
    mongo_query = {}
    for filter_item in filters:
        field_code, condition = _build_condition(filter_item)
        _add_condition(mongo_query, field_code, condition)
    return mongo_query


def _build_condition(filter_item):
    """Return the Mongo field of one filter and the condition on it."""
    if not isinstance(filter_item, dict):
        raise InvalidFilterError("A filter must be an object.")
    field = filter_item.get("field")
    if not isinstance(field, (list, tuple)) or len(field) != 2 or not isinstance(field[1], dict):
        raise InvalidFilterError("A filter field must hold a table name and a column.")

    table_name, field_info = field
    field_code = field_info.get("code")
    field_type = field_info.get("type")
    operator = filter_item.get("operator")
    value = filter_item.get("value")

    if not isinstance(table_name, str) or not table_name.strip():
        raise InvalidFilterError("No table name")
    if not field_code:
        raise InvalidFilterError("No columns name")
    if not isinstance(field_code, str) or not _FIELD_CODE.fullmatch(field_code):
        raise InvalidFilterError("Invalid column name")
    if not isinstance(field_type, str) or not field_type.strip():
        raise InvalidFilterError("No field type")
    if not isinstance(operator, str) or not operator:
        raise InvalidFilterError("No operator")
    if value != 0 and not value:  # Allow 0 and False as valid values
        raise InvalidFilterError("No value provided.")

    if table_name == "users" and field_code == "has_backup":
        if operator not in ("EQUALS", "NOT EQUALS") or not isinstance(value, bool):
            raise InvalidFilterError("Backup filters require a boolean comparison.")
        has_backup = value if operator == "EQUALS" else not value
        return "backup_id", ({"$ne": None} if has_backup else None)

    # The user of an audit entry is embedded in it.
    if table_name == "audit-trails" and field_code in ["full_name", "email"]:
        field_code = f"user.{field_code}"

    return field_code, _build_query_for_operator(operator, value, field_type)


def _build_query_for_operator(operator, value, field_type="string"):
    """Return the Mongo condition of one operator."""
    if operator == "IN":
        # Links saved before 0.3.4 hold a single text instead of a list.
        values = value if isinstance(value, list) else [value]
        for item in values:
            _check_scalar(item)
        if field_type != "string":
            return {"$in": values}
        # One of these texts, whatever the case.
        return {"$in": [re.compile(f"^{re.escape(str(item).strip())}$", re.IGNORECASE) for item in values]}

    _check_scalar(value)
    if operator == "EQUALS":
        return value
    if operator == "NOT EQUALS":
        return {"$ne": value}
    if operator == "CONTAINS":
        if not isinstance(value, str):
            raise InvalidFilterError("Value for 'CONTAINS' operator must be a string.")
        # The user types a text, not a regular expression.
        return {"$regex": re.escape(value.strip()), "$options": "i"}
    if operator in ("BEFORE", "AFTER"):
        return {_RANGE_OPERATORS[operator]: _parse_date(operator, value)}
    if operator in ("GREATER THAN", "LESS THAN"):
        return {_RANGE_OPERATORS[operator]: value}
    raise InvalidFilterError(f"Unsupported operator: {operator}")


def _check_scalar(value):
    """An object would let the client send its own Mongo operators."""
    if not isinstance(value, (str, int, float, bool)):
        raise InvalidFilterError("A filter value must be a text, a number or a boolean.")
    if isinstance(value, str) and not value.strip():
        raise InvalidFilterError("A filter value cannot be blank.")


def _parse_date(operator, value):
    if isinstance(value, str):
        for date_format in _DATE_FORMATS:
            try:
                return datetime.strptime(value, date_format)
            except ValueError:
                continue
    raise InvalidFilterError(f"Value for '{operator}' operator must be a date string.")


def _add_condition(mongo_query, field_code, condition):
    """Add a condition without replacing the ones already set on the same field."""
    if field_code not in mongo_query:
        mongo_query[field_code] = condition
        return
    current = mongo_query[field_code]
    ranges = set(_RANGE_OPERATORS.values())
    if (isinstance(current, dict) and isinstance(condition, dict)
            and set(current) <= ranges and set(condition) <= ranges
            and not set(current) & set(condition)):
        current.update(condition)
        return
    mongo_query.setdefault("$and", []).append({field_code: condition})
