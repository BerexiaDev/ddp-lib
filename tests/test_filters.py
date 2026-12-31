import json
import unittest
from datetime import datetime

from ddp_lib.filters import InvalidFilterError, build_filters


def item(code, field_type, operator, value, table="populations"):
    return {"field": [table, {"code": code, "type": field_type}], "operator": operator, "value": value}


class BuildFiltersTest(unittest.TestCase):
    def test_no_filter_matches_everything(self):
        for empty in ([], "[]", "", None):
            self.assertEqual(build_filters(empty), {})

    def test_accepts_a_json_text(self):
        self.assertEqual(build_filters(json.dumps([item("status", "choice", "EQUALS", "FAILED")])),
                         {"status": "FAILED"})

    def test_date_range_keeps_both_bounds(self):
        query = build_filters([
            item("created_at", "date", "AFTER", "2026-12-01T23:59:59.999Z"),
            item("created_at", "date", "BEFORE", "2026-12-10T00:00:00Z"),
        ])
        self.assertEqual(query, {"created_at": {"$gt": datetime(2026, 12, 1, 23, 59, 59, 999000),
                                                "$lt": datetime(2026, 12, 10)}})

    def test_repeated_conditions_on_a_field_must_all_match(self):
        query = build_filters([item("name", "string", "CONTAINS", v) for v in ("a", "b", "c")])
        self.assertEqual(query["name"]["$regex"], "a")
        self.assertEqual([c["name"]["$regex"] for c in query["$and"]], ["b", "c"])
        # The same bound twice is not a range.
        query = build_filters([item("score", "number", "LESS THAN", v) for v in (80, 50)])
        self.assertEqual(query, {"score": {"$lt": 80}, "$and": [{"score": {"$lt": 50}}]})

    def test_contains_takes_the_text_literally(self):
        self.assertEqual(build_filters([item("name", "string", "CONTAINS", " a(b.* ")]),
                         {"name": {"$regex": r"a\(b\.\*", "$options": "i"}})

    def test_in_matches_whole_texts_in_any_case(self):
        patterns = build_filters([item("name", "string", "IN", ["Client", "a(b"])])["name"]["$in"]
        self.assertTrue(patterns[0].match("CLIENT"))
        self.assertFalse(patterns[0].match("clients"))
        self.assertTrue(patterns[1].match("A(B"))

    def test_in_with_a_single_text_is_one_value(self):
        self.assertEqual(len(build_filters([item("name", "string", "IN", "abc")])["name"]["$in"]), 1)

    def test_in_on_a_choice_is_exact(self):
        self.assertEqual(build_filters([item("status", "choice", "IN", ["QUEUED", "RUNNING"])]),
                         {"status": {"$in": ["QUEUED", "RUNNING"]}})

    def test_false_and_zero_are_values(self):
        self.assertEqual(build_filters([item("status", "choice", "EQUALS", False),
                                        item("score", "number", "EQUALS", 0)]), {"status": False, "score": 0})

    def test_audit_user_fields_are_embedded(self):
        self.assertEqual(build_filters([item("email", "string", "CONTAINS", "x", "audit-trails")]),
                         {"user.email": {"$regex": "x", "$options": "i"}})

    def test_users_with_or_without_backup(self):
        self.assertEqual(build_filters([item("has_backup", "choice", "EQUALS", True, "users")]),
                         {"backup_id": {"$ne": None}})
        self.assertEqual(build_filters([item("has_backup", "choice", "EQUALS", False, "users")]),
                         {"backup_id": None})
        self.assertEqual(build_filters([item("has_backup", "choice", "NOT EQUALS", True, "users")]),
                         {"backup_id": None})

    def test_rejects_mongo_operators(self):
        for code in ("$where", "$or", "a.$b", "a..b", "", 5, "name\n"):
            with self.subTest(code=code), self.assertRaises(InvalidFilterError):
                build_filters([item(code, "string", "EQUALS", "1")])
        for operator, value in (("EQUALS", {"$ne": 1}), ("LESS THAN", {"$gt": 1}), ("IN", [{"$gt": 1}])):
            with self.subTest(value=value), self.assertRaises(InvalidFilterError):
                build_filters([item("name", "choice", operator, value)])

    def test_rejects_malformed_filters(self):
        for bad in ({}, "text", {"field": None}, {"field": ["a"]}, item("name", "string", "NEAR", "a"),
                    item("name", "string", "CONTAINS", ""), item("created_at", "date", "BEFORE", "yesterday")):
            with self.subTest(bad=bad), self.assertRaises(InvalidFilterError):
                build_filters([bad])

    def test_rejects_blank_strings_including_individual_in_values(self):
        for operator, value in (("CONTAINS", "  "), ("EQUALS", "\t"), ("IN", ["a", "  "]), ("IN", [""])):
            with self.subTest(operator=operator, value=value), self.assertRaises(InvalidFilterError):
                build_filters([item("name", "string", operator, value)])

    def test_malformed_lists_and_special_fields_cannot_skip_validation(self):
        for filters in (1, {}, "not json", "null", "{}", [item("has_backup", "choice", "EQUALS", {"bad": True}, "users")],
                        [item("has_backup", "choice", "EQUALS", "false", "users")],
                        [item("status", ["choice"], "EQUALS", "OK")]):
            with self.subTest(filters=filters), self.assertRaises(InvalidFilterError):
                build_filters(filters)

    def test_audit_search_maps_bad_filters_to_a_client_error(self):
        from ddp_lib.audit_logger.service.audit_service import get_audit_logs_paginated

        for body in (None, [], {"filters": [item("action", "choice", "EQUALS", {})]}):
            with self.subTest(body=body):
                response, status = get_audit_logs_paginated({}, body)
                self.assertEqual(status, 400)
                self.assertEqual(response["status"], "fail")


if __name__ == "__main__":
    unittest.main()
