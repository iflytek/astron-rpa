import unittest

from astronverse.executor.flow.params import Param


class FlowParamTests(unittest.TestCase):
    def test_literal_fragments_are_joined_in_order(self):
        for fragments in (("hello",), ("hello", " world"), ("hello", " ", "world")):
            with self.subTest(fragments=fragments):
                payload = [{"type": "str", "value": fragment} for fragment in fragments]
                parsed = Param(None).parse_param({"name": "message", "value": payload})

                self.assertEqual(parsed.value, "".join(fragments))
                self.assertFalse(parsed.need_eval)

    def test_mixed_fragments_still_require_evaluation(self):
        payload = [{"type": "str", "value": "hello "}, {"type": "var", "value": "name"}]
        parsed = Param(None).parse_param({"name": "message", "value": payload})

        self.assertEqual(parsed.value, "str('hello ')+str(name)")
        self.assertTrue(parsed.need_eval)
