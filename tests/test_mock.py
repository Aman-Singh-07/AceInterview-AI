def test_mock_granite_ai(mock_granite_ai):
    from agents.clients.granite_client import generate_ai_response
    
    mock_granite_ai.return_value = ('{"mocked": true}', None)
    
    result_text, error = generate_ai_response("system", "user")
    
    assert result_text == '{"mocked": true}'
    assert error is None
    mock_granite_ai.assert_called_once_with("system", "user")
