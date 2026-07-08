import pytest
from utils.json_cleaner import (
    strip_code_fences,
    strip_prefixes,
    extract_json_block,
    remove_trailing_commas,
    balance_braces,
    unwrap_known_wrappers,
    clean_and_parse_json,
    merge_with_fallback,
    safe_get
)

def test_strip_code_fences():
    # Happy path: Markdown block
    assert strip_code_fences("```json\n{\"a\": 1}\n```") == '{"a": 1}'
    assert strip_code_fences("```\n{\"a\": 1}\n```") == '{"a": 1}'
    assert strip_code_fences("Some text\n```json\n{\"a\": 1}\n```\nMore text") == '{"a": 1}'
    
    # Just plain text
    assert strip_code_fences('{"a": 1}') == '{"a": 1}'
    
def test_strip_prefixes():
    assert strip_prefixes('Response: {"a": 1}') == '{"a": 1}'
    assert strip_prefixes('Your Response: {"a": 1}') == '{"a": 1}'
    assert strip_prefixes('Output: {"a": 1}') == '{"a": 1}'
    assert strip_prefixes('Answer: {"a": 1}') == '{"a": 1}'
    assert strip_prefixes('FUNCTION: {"a": 1}') == '{"a": 1}'
    assert strip_prefixes('{"a": 1}') == '{"a": 1}'

def test_extract_json_block():
    # Valid objects and arrays
    assert extract_json_block('here is json: {"a": 1} end') == '{"a": 1}'
    assert extract_json_block('here is list: [1, 2] end') == '[1, 2]'
    
    # Nested braces and strings
    assert extract_json_block('{"a": "{ nested }"} trailing') == '{"a": "{ nested }"}'
    assert extract_json_block('{"a": "[ nested ]"} trailing') == '{"a": "[ nested ]"}'
    
    # Truncated json
    assert extract_json_block('here: {"a": ') == '{"a": '
    
    # No json
    assert extract_json_block('no json here') is None

def test_remove_trailing_commas():
    assert remove_trailing_commas('{"a": 1,}') == '{"a": 1}'
    assert remove_trailing_commas('[1, 2,]') == '[1, 2]'
    
    # Spacing and newlines
    assert remove_trailing_commas('{"a": 1,\n}') == '{"a": 1\n}'
    
    # Keep commas in strings
    assert remove_trailing_commas('{"a": "hello, world,"}') == '{"a": "hello, world,"}'

def test_balance_braces():
    # Truncated string
    assert balance_braces('{"a": "value') == '{"a": "value"}'
    
    # Truncated value and brace
    assert balance_braces('{"a": 1') == '{"a": 1}'
    
    # Truncated with trailing comma
    assert balance_braces('{"a": 1,') == '{"a": 1}'
    
    # Truncated with trailing colon
    assert balance_braces('{"a":') == '{"a": null}'
    
    # Nested arrays/objects
    assert balance_braces('{"a": [1, 2') == '{"a": [1, 2]}'

def test_unwrap_known_wrappers():
    # Known wrapper
    assert unwrap_known_wrappers({"response": {"a": 1}}) == {"a": 1}
    assert unwrap_known_wrappers({"result": {"a": 1}}) == {"a": 1}
    assert unwrap_known_wrappers({"data": [{"a": 1}]}) == [{"a": 1}]
    
    # Multiple keys (should not unwrap)
    assert unwrap_known_wrappers({"response": {"a": 1}, "other": 2}) == {"response": {"a": 1}, "other": 2}
    
    # Find expected key inside nested object
    assert unwrap_known_wrappers({"foo": {"score": 8}}, expected_keys=["score"]) == {"score": 8}
    
    # Do not unwrap if top level already has expected key
    assert unwrap_known_wrappers({"score": 8, "foo": {"a": 1}}, expected_keys=["score"]) == {"score": 8, "foo": {"a": 1}}

def test_clean_and_parse_json():
    # Perfect JSON
    assert clean_and_parse_json('{"a": 1}') == {"a": 1}
    
    # Dirty JSON: prefix, markdown, trailing comma, wrapper
    dirty = '''
    Sure, here is the answer:
    ```json
    {
      "response": {
        "a": 1,
        "b": [1, 2,],
      }
    }
    ```
    Good luck!
    '''
    assert clean_and_parse_json(dirty) == {"a": 1, "b": [1, 2]}
    
    # Truncated JSON
    assert clean_and_parse_json('{"score": 85, "summary": "Looks') == {"score": 85, "summary": "Looks"}
    
    # Unrecoverable JSON
    assert clean_and_parse_json('Hello world') is None
    assert clean_and_parse_json('{"a": 1 {bad format') is None

def test_merge_with_fallback():
    fallback = {"a": 1, "b": "default", "c": [1, 2]}
    
    # Completely missing keys
    assert merge_with_fallback({}, fallback) == {"a": 1, "b": "default", "c": [1, 2]}
    
    # Partially present keys
    assert merge_with_fallback({"a": 2, "c": [3]}, fallback) == {"a": 2, "b": "default", "c": [3]}
    
    # Type fixing
    assert merge_with_fallback({"a": "2", "c": 3}, fallback) == {"a": 2, "b": "default", "c": ["3"]}
    
    # Non-dict inputs
    assert merge_with_fallback(None, fallback) == fallback
    assert merge_with_fallback([], fallback) == fallback

def test_safe_get():
    assert safe_get({"a": 1}, "a") == 1
    assert safe_get({"a": 1}, "b", 2) == 2
    assert safe_get(None, "a", 3) == 3
    assert safe_get([1, 2], "a", 4) == 4
