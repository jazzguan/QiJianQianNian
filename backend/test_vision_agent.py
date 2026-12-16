import json
import os
import unittest
from unittest.mock import patch

from PIL import Image

from app.providers import AgentStepResult, ProviderError, ProviderHTTPError, provider_status, text_completion, vision_agent_step
from app.vision_agent import TOOLS, _arguments, review_ear_crops, run_agent_loop, visual_message


def tool(name, args):
    return {'id': 'fixture', 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}


class VisionAgentTests(unittest.TestCase):
    def test_ear_crop_review_accepts_only_listed_candidates(self):
        patch_photo = Image.new('RGBA', (30, 50), '#958037')
        cases = {'left-front': {'base': patch_photo, 'seam': patch_photo}, 'right-side': {'base': patch_photo}}
        response = AgentStepResult('', [tool('choose_crop', {'choice': 'seam'})], None)
        invalid = AgentStepResult('', [tool('choose_crop', {'choice': 'crown'})], None)
        with patch('app.vision_agent.provider_status',
                   return_value={'visionConfigured': True, 'vlmProvider': 'chat-completions'}), \
             patch('app.vision_agent.vision_agent_step', side_effect=[response, invalid, ProviderError('offline')]) as model:
            self.assertEqual(review_ear_crops(cases), {'left-front': 'seam'})
            self.assertEqual(review_ear_crops(cases), {})
        messages, tools = model.call_args_list[0].args
        self.assertEqual(len(messages[0]['content']), 2)
        self.assertEqual(tools[0]['name'], 'choose_crop')

    def test_tool_schema_validates_whitelist_and_clamps_values(self):
        evidence = {'region': 'belly', 'observation': '腹部过厚', 'root_cause': '深度估计偏差'}
        self.assertEqual(_arguments('edit_geometry', {**evidence, 'action': 'adjust_depth', 'value': 8})['value'], 1.35)
        for args in ({'action': 'trim_foot', 'value': True}, {'action': 'trim_foot', 'value': float('nan')},
                     {'action': 'trim_foot', 'value': .03, 'expression': 'test'}):
            with self.assertRaises(ValueError):
                _arguments('edit_geometry', {**evidence, **args})
        with self.assertRaises(ValueError):
            _arguments('retexture', {**evidence, 'recipe_patch': {'unknown': 1}})

    def test_run_loop_passes_closeup_and_rejects_second_rerun(self):
        rerun = {'engine': 'hunyuan', 'use_views': True, 'observation': '纹饰模糊', 'root_cause': '材质退化'}
        steps = [
            AgentStepResult('', [tool('inspect_closeup', {'region': 'belly', 'reason': '纹饰'})], None),
            AgentStepResult('', [tool('rerun_3d_generation', rerun)], None),
            AgentStepResult('', [tool('rerun_3d_generation', rerun)], None),
            AgentStepResult('', [], {'summary': '已完成', 'accept_version': 'v1',
                                     'checklist': dict(front_detail='pass', side_back='pass', seams='minor')}),
        ]
        observed, invoked, trace = [], [], []

        def mock_step(history, _tools):
            observed.append(list(history))
            return steps.pop(0)

        def execute(name, _):
            invoked.append(name)
            return {'status': 'accepted'}, b'closeup' if name == 'inspect_closeup' else None

        with patch('app.vision_agent.vision_agent_step', side_effect=mock_step):
            run_agent_loop(lambda: ({'version': 'v1'}, [b'overview']), execute, trace.append, stage='skin')
        self.assertEqual(invoked, ['inspect_closeup', 'rerun_3d_generation', 'finish'])
        self.assertIn('Y2xvc2V1cA==', str(observed[1]))
        self.assertEqual([record['status'] for record in trace], ['accepted', 'accepted', 'rejected', 'accepted'])
        self.assertEqual([(item['inspectCount'], item['editCount']) for item in trace], [(1, 0), (1, 1), (1, 1), (1, 1)])

    def test_stage_and_version_gate_leave_budget_available(self):
        edit = {'region': 'ear_right', 'action': 'adjust_depth', 'value': .88, 'observation': '耳部太厚',
                'root_cause': '深度偏差'}
        inspect = {'region': 'ear_right', 'reason': '确认耳厚'}
        scripted = [('retexture', {}), ('edit_geometry', edit), ('inspect_closeup', inspect),
                    ('edit_geometry', edit), ('edit_geometry', edit), ('inspect_closeup', inspect), ('edit_geometry', edit),
                    ('defer', {'reason': '未通过', 'next_step': '复查厚度'})]
        version = 'v1'
        trace = []

        def director(_, tools):
            self.assertNotIn('retexture', {item['name'] for item in tools})
            if len(scripted) == 1:
                self.assertEqual({item['name'] for item in tools}, {'finish', 'defer'})
            name, args = scripted.pop(0)
            return AgentStepResult('', [tool(name, args)], None)

        def execute(name, _):
            nonlocal version
            if name == 'edit_geometry':
                version = 'v2' if version == 'v1' else 'v3'
            return {'status': 'observed' if name == 'inspect_closeup' else 'accepted',
                    'version': version}, b'closeup' if name == 'inspect_closeup' else None

        with patch('app.vision_agent.vision_agent_step', side_effect=director):
            run_agent_loop(lambda: ({'version': version}, []), execute, trace.append, stage='bone')
        self.assertEqual([step['editCount'] for step in trace], [0, 0, 0, 1, 1, 1, 2, 2])
        self.assertEqual([step['status'] for step in trace[:5]], ['rejected', 'rejected', 'observed', 'accepted', 'rejected'])

    def test_provider_failure_keeps_version_without_passing_stage(self):
        trace = []
        with patch('app.vision_agent.vision_agent_step', side_effect=ProviderError('network unavailable')):
            passed = run_agent_loop(
                lambda: ({'version': 'v1'}, []),
                lambda name, args: ({'status': 'accepted', 'version': args['accept_version']}, None),
                trace.append, stage='bone',
            )
        self.assertFalse(passed)
        self.assertEqual(trace[-1]['version'], 'v1')
        self.assertFalse(trace[-1]['stagePassed'])

    def test_director_sees_requested_closeup_before_passing_with_last_inspection(self):
        checklist = dict(silhouette='pass', attachments='pass', mouth_cavity='pass', foot_base='pass')
        trace = []
        replies = [
            AgentStepResult('', [tool('inspect_closeup', {
                'region': 'ear_left', 'reason': '检查耳孔', 'checklist': checklist,
            })], None),
            AgentStepResult('', [tool('finish', {
                'accept_version': 'v1', 'summary': '复核特写通过', 'checklist': checklist,
            })], None),
        ]
        tools_seen = []

        def execute(action, _):
            tools_seen.append(action)
            if action == 'inspect_closeup':
                return {'status': 'observed', 'imageUrl': 'ear.png'}, b'closeup'
            return {'status': 'accepted', 'version': 'v1'}, None

        with patch('app.vision_agent.vision_agent_step', side_effect=replies) as model:
            self.assertTrue(run_agent_loop(lambda: ({'version': 'v1'}, []), execute, trace.append,
                                           stage='bone', inspect_budget=1))
        self.assertEqual(tools_seen, ['inspect_closeup', 'finish'])
        self.assertIn('Y2xvc2V1cA==', str(model.call_args_list[1].args[0]))
        self.assertEqual(trace[-1]['reason'], '复核特写通过')

    def test_photographed_blocked_ear_prevents_unrelated_edit_and_finish(self):
        checklist = dict(silhouette='pass', attachments='pass', mouth_cavity='minor', foot_base='pass')
        finish = {'accept_version': 'v1', 'summary': '模型完好', 'checklist': checklist}
        edit = {'action': 'deepen_cavity', 'value': .8, 'region': 'mouth_top',
                'observation': '内腔偏浅', 'root_cause': '深度不足'}
        closeup = {'region': 'ear_right', 'reason': '核对耳孔'}
        repair = {'part_type': 'pair_ears', 'bbox': [.55, .15, .88, .39], 'mirror': True,
                  'region': 'ear_right', 'observation': '耳孔被堵', 'root_cause': '原网格粘连'}
        steps = [('finish', finish), ('edit_geometry', edit), ('inspect_closeup', closeup), ('repair_part', repair),
                 ('finish', {**finish, 'accept_version': 'v2'})]
        trace = []
        version = 'v1'

        def execute(name, _):
            nonlocal version
            if name == 'repair_part':
                version = 'v2'
            return {'status': 'observed' if name == 'inspect_closeup' else 'accepted', 'version': version,
                    'improvedChecklistItem': 'attachments' if name == 'repair_part' else None}, b'evidence'

        def observation():
            return {'version': version, 'photoEarHoles': [{'throughMesh': version == 'v2'}]}, []

        replies = [AgentStepResult('', [tool(name, args)], None) for name, args in steps]
        with patch('app.vision_agent.vision_agent_step', side_effect=replies):
            self.assertTrue(run_agent_loop(observation, execute, trace.append, stage='bone'))
        self.assertEqual([item['status'] for item in trace], ['rejected', 'rejected', 'observed', 'accepted', 'accepted'])
        self.assertEqual([item['editCount'] for item in trace], [0, 0, 0, 1, 1])

    @patch.dict(os.environ, {'QJQN_OFFLINE_DEMO': '0', 'QJQN_VISION_PROVIDER': 'gemini', 'GEMINI_API_KEY': 'fake'})
    def test_gemini_fallback_and_native_parts(self):
        native = {'functionCall': {'name': 'finish', 'args': {'accept_version': 'v1'}}, 'thoughtSignature': 'opaque'}
        response = {'candidates': [{'content': {'parts': [native]}}]}
        with patch('app.providers.post_json', return_value=response) as post:
            result = vision_agent_step([visual_message('看看', b'picture')], TOOLS)
            self.assertEqual(result.native_parts, [native])
            self.assertIn('functionDeclarations', post.call_args.args[1]['tools'][0])
        fallback = {'candidates': [{'content': {'parts': [{'text': '{"tool":"finish","args":{"accept_version":"v1"}}'}]}}]}
        with patch('app.providers.post_json', side_effect=[ProviderHTTPError(422, 'unsupported tools'), fallback]) as post:
            result = vision_agent_step([visual_message('看看', b'picture')], TOOLS)
        self.assertEqual(result.tool_calls[0]['function']['name'], 'finish')
        self.assertNotIn('tools', post.call_args.args[1])
        self.assertEqual(post.call_args.args[1]['generationConfig']['responseMimeType'], 'application/json')

    @patch.dict(os.environ, {'QJQN_OFFLINE_DEMO': '0', 'QJQN_VISION_PROVIDER': 'chat-completions', 'ATRIA_API_KEY': 'fake'})
    def test_openai_chat_uses_function_tools_and_multimodal_messages(self):
        call = tool('inspect_closeup', {'region': 'foot', 'reason': '器足'})
        with patch('app.providers.post_json', return_value={'choices': [{'message': {'tool_calls': [call]}}]}) as post:
            result = vision_agent_step([visual_message('看看', b'picture')], TOOLS)
        self.assertEqual(result.tool_calls, [call])
        body = post.call_args.args[1]
        self.assertEqual(body['tools'][0]['type'], 'function')
        self.assertEqual(body['messages'][0]['content'][1]['type'], 'image_url')

    @patch.dict(os.environ, {'QJQN_OFFLINE_DEMO': '0', 'QJQN_VISION_PROVIDER': 'chat-completions',
                             'ATRIA_BASE_URL': 'https://text.example/v1', 'ATRIA_API_KEY': 'text-key',
                             'ATRIA_MODEL': 'text-model', 'VISION_CHAT_BASE_URL': 'https://vision.example/v1',
                             'VISION_CHAT_API_KEY': 'vision-key', 'VISION_CHAT_MODEL': 'vision-model'})
    def test_dedicated_chat_vision_leaves_text_service_isolated(self):
        with patch('app.providers.post_json', return_value={'choices': [{'message': {'content': '{"ok":true}'}}]}) as post:
            self.assertTrue(vision_agent_step([visual_message('检查', b'picture')], []).final_json['ok'])
            self.assertEqual(post.call_args.args[0], 'https://vision.example/v1/chat/completions')
            self.assertEqual(post.call_args.args[2], {'Authorization': 'Bearer vision-key'})
            self.assertEqual(provider_status()['visionModel'], 'vision-model')
            text_completion([{'role': 'user', 'content': 'Hello'}])
            self.assertEqual(post.call_args.args[0], 'https://text.example/v1/chat/completions')
            self.assertEqual(post.call_args.args[2], {'Authorization': 'Bearer text-key'})

    @patch.dict(os.environ, {'QJQN_OFFLINE_DEMO': '0', 'QJQN_VISION_PROVIDER': 'chat-completions',
                             'VISION_CHAT_BASE_URL': 'https://vision.example/v1', 'VISION_CHAT_API_KEY': 'vision-key',
                             'VISION_CHAT_MODEL': 'vision-model'})
    def test_round_with_prose_falls_back_to_json_tool_protocol(self):
        def message(content):
            return {'choices': [{'message': {'content': content}}]}

        responses = [message('I need to inspect the ear.'), message(
            '<think>Choose the ear.</think>\n```json\n{"tool":"inspect_closeup","args":{"region":"ear_right"}}\n```',
        )]
        with patch('app.providers.post_json', side_effect=responses) as post:
            result = vision_agent_step([visual_message('检查', b'picture')], TOOLS)
        self.assertEqual(result.tool_calls[0]['function']['name'], 'inspect_closeup')
        self.assertIn('tools', post.call_args_list[0].args[1])
        self.assertEqual(post.call_args.args[1]['response_format'], {'type': 'json_object'})
        self.assertGreater(post.call_args.args[1]['max_completion_tokens'], 2048)
        self.assertNotIn('tools', post.call_args.args[1])
