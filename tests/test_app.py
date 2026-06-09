import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app


class FakeChatCompletions:
    def __init__(self, content):
        self.content = content
        self.kwargs = None

    def create(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))]
        )


class FakeClient:
    def __init__(self, content):
        self.chat = SimpleNamespace(completions=FakeChatCompletions(content))


class AppTestCase(unittest.TestCase):
    def setUp(self):
        app.app.config.update(TESTING=True, SECRET_KEY='test-secret')
        self.client = app.app.test_client()

    def mission_payload(self):
        return {
            'goals': [
                {'goal': 'Run a 5K', 'timeframe': '3months', 'priority': 'high'}
            ],
            'profile': {
                'name': 'Recruit',
                'experience': 'beginner',
                'physical': '5',
                'technical': '4',
                'timeAvailable': '6'
            }
        }

    def test_app_imports_without_openai_api_key(self):
        self.assertEqual(app.app.name, 'app')

    def test_submit_goals_rejects_invalid_payload(self):
        response = self.client.post('/submit_goals', json={'goals': []})

        self.assertEqual(response.status_code, 400)
        self.assertIn('error', response.get_json())

    def test_submit_goals_parses_json_schedule_and_saves_goals(self):
        fake = FakeClient(json.dumps({
            'Wednesday': ['Tempo run'],
            'Monday': ['Easy run']
        }))

        with patch('app.get_openai_client', return_value=fake):
            response = self.client.post('/submit_goals', json=self.mission_payload())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {'success': True})
        self.assertEqual(
            fake.chat.completions.kwargs['response_format'],
            {'type': 'json_object'}
        )
        with self.client.session_transaction() as sess:
            self.assertEqual(sess['goals'][0]['goal'], 'Run a 5K')
            self.assertEqual(list(sess['schedule'].keys()), ['Monday', 'Wednesday'])

    def test_chat_uses_saved_goals(self):
        fake = FakeClient('ATTENTION, RECRUIT! Proceed.')
        with self.client.session_transaction() as sess:
            sess['goals'] = [{'goal': 'Run a 5K', 'timeframe': '3months', 'priority': 'high'}]

        with patch('app.get_openai_client', return_value=fake):
            response = self.client.post('/chat', json={'message': 'Status?'})

        self.assertEqual(response.status_code, 200)
        self.assertIn('ATTENTION', response.get_json()['response'])
        system_prompt = fake.chat.completions.kwargs['messages'][0]['content']
        self.assertIn('Run a 5K', system_prompt)


if __name__ == '__main__':
    unittest.main()
