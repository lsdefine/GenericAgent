import unittest
from types import SimpleNamespace
from unittest.mock import patch

import agentmain


class WorkingMemoryTests(unittest.TestCase):
    @patch.object(agentmain, 'get_system_prompt', return_value='')
    @patch.object(agentmain.GenericAgent, 'load_llm_sessions')
    @patch.object(agentmain, 'agent_runner_loop', return_value=())
    def test_recent_requests_keep_middle_constraints(self, runner, *_):
        agent = agentmain.GenericAgent()
        agent.llmclient = SimpleNamespace(backend=SimpleNamespace())
        agent.verbose = False
        request = ('a' * 990 + '\nKeep originals.').ljust(2000, 'b')
        def submit(query):
            agent.put_task(query)
            agent.task_queue.put('stop')
            agent.run()
            self.assertEqual(runner.call_args.args[2], query)
            agent.handler.current_turn = 1
            return agent.handler._get_anchor_prompt()

        expected = request.replace('\n', ' ')
        self.assertIn(expected, submit(request))
        agent.history.append('[Agent] Ready')
        self.assertIn(expected, submit('Proceed'))
        anchor = submit('Done')
        self.assertIn('a' * 100 + ' ... ' + 'b' * 100, anchor)
        self.assertNotIn('Keep originals.', anchor)
