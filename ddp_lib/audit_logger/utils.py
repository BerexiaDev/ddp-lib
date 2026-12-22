import copy

from typing import Union
from flask import Request

IGNORE_PATHS = [
    "/auth/login",
    "/auth/register",
    "/auth/logout",
    "/auth/refresh",
    "/auth/forgot-password",
    "/auth/reset-password",
    "/api/audit-trails",
]

REDACTED = "********"
SECRET_KEY_PARTS = ("password", "passwd", "pwd", "secret", "apikey", "accesskey", "privatekey",
                    "connstring", "connectionstring")


def is_secret_key(key) -> bool:
    name = str(key).lower().replace("_", "").replace("-", "")
    return name.endswith("token") or any(part in name for part in SECRET_KEY_PARTS)


def redact_secrets(value):
    """Copy a value, masking the ones stored under a secret key.

    Empty values and booleans are kept: they only tell whether a secret is set.
    """
    if isinstance(value, dict):
        return {
            key: REDACTED if is_secret_key(key) and item and not isinstance(item, bool) else redact_secrets(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact_secrets(item) for item in value]
    return value


def get_json_body(req: Request) -> Union[list, dict]:
    try:
        body = req.json or {}
    except Exception:
        body = {}

    return body


def get_only_changed_values(old_data: dict, new_data: dict):
    diff_dict = {}
    old_dict = {}

    for key in new_data:
        if key in old_data:
            if isinstance(new_data[key], dict) and isinstance(old_data[key], dict):
                # If both values are dictionaries, recursively compare them
                new_diff, old_diff = get_only_changed_values(old_data[key], new_data[key])
                if new_diff:
                    diff_dict[key] = new_diff
                if old_diff:
                    old_dict[key] = old_diff
            elif isinstance(new_data[key], list) and isinstance(old_data[key], list):
                if len(new_data[key]) > 0 and isinstance(new_data[key][0], dict):
                    new_dat = []
                    old_dat = []
                    for ind, val in enumerate(new_data[key]):
                        if ind >= len(old_data[key]):
                            new_dat.append(val)
                            continue
                        new_diff, old_diff = get_only_changed_values(old_data[key][ind], val)
                        if new_diff:
                            new_dat.append(new_diff)
                        if old_diff:
                            old_dat.append(old_diff)
                    if new_dat:
                        diff_dict[key] = new_dat
                    if old_dat:
                        old_dict[key] = old_dat
                else:
                    new_d1 = copy.deepcopy(new_data[key])
                    old_d1 = copy.deepcopy(old_data[key])
                    try:
                        new_d1.sort()
                        old_d1.sort()
                    except TypeError:
                        if new_data[key] != old_data[key]:
                            diff_dict[key] = new_data[key]
                            old_dict[key] = old_data[key]
                    else:
                        if new_d1 != old_d1:
                            diff_dict[key] = new_data[key]
                            old_dict[key] = old_data[key]
            elif new_data[key] != old_data[key]:
                # If the values are different, add to the diff_dict
                diff_dict[key] = new_data[key]
                old_dict[key] = old_data[key]
        else:
            # If the key is not present in dict2, add to the diff_dict
            diff_dict[key] = new_data[key]

    return diff_dict, old_dict


def get_only_changed_values_and_id(old_data: dict, new_data: dict):
    diff_dict, old_dict = get_only_changed_values(old_data, new_data)

    if "_id" in old_data:
        diff_dict["_id"] = old_data.get("_id")
        diff_dict.pop("id", None)

    return diff_dict, old_dict


def get_action(http_method: str, status_code: int) -> str:
    # if http_method == "GET":
    #     return "RETRIEVE"

    if http_method == "POST":
        if status_code == 201:
            return "CREATE"
        return "UPDATE"

    if http_method == "PUT" or http_method == "PATCH":
        return "UPDATE"

    if http_method == "DELETE":
        return "DELETE"


def get_primary_key_value(key_list: list, data: dict):
    if not isinstance(data, dict):
        return None

    if len(key_list) == 1:
        return data.get(key_list[0])

    return get_primary_key_value(key_list[1:], data.get(key_list[0]))
