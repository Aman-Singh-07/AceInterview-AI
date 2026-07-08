import pytest
from app import create_app
from flask import session

@pytest.fixture
def app():
    """Create and configure a new app instance for each test."""
    app = create_app()
    app.config.update({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SESSION_TYPE": "filesystem",  # Ensure session works locally
    })

    yield app

@pytest.fixture
def client(app):
    """A test client for the app."""
    return app.test_client()

@pytest.fixture
def runner(app):
    """A test runner for the app's click commands."""
    return app.test_cli_runner()

from unittest.mock import patch

@pytest.fixture
def mock_granite_ai():
    """Mocks the generate_ai_response at all call sites to prevent real API calls."""
    with patch('agents.clients.granite_helper.generate_ai_response') as mock_helper, \
         patch('agents.clients.bob_client.generate_ai_response') as mock_bob, \
         patch('agents.resume.resume_agent.generate_ai_response') as mock_resume, \
         patch('agents.clients.granite_client.generate_ai_response') as mock_base:
        
        # We'll just yield the helper mock since it's the most commonly used,
        # and tests can configure its return_value. We'll set the others to
        # mirror whatever the helper mock is configured to do.
        mock_helper.return_value = ('{}', None)
        mock_bob.side_effect = mock_helper
        mock_resume.side_effect = mock_helper
        mock_base.side_effect = mock_helper
        
        yield mock_helper
