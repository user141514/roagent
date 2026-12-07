from __future__ import annotations

import json
import threading

import httpx
import pytest

from roagent.api_chat_model import ApiChatModel
from roagent.chat_providers import ProviderError, ProviderOutcomeUnknown


def sse(*values):
    return ''.join('data: '+(v if isinstance(v,str) else json.dumps(v))+'\n\n' for v in values)


def model(protocol, handler, key='private-test-key'):
    return ApiChatModel(settings={'api_protocol':protocol,'base_url':'https://model.example/v1','model':'test-model'},
                        api_key=key,cancel=threading.Event(),transport=httpx.MockTransport(handler))


def generate(worker, output, messages=None, tools=None):
    return worker.generate(workspace='.',model='api/test-model',system='Be precise.',
                           messages=messages or [{'role':'user','content':'inspect'}],
                           tools=tools or [],on_delta=output.append)


def test_chat_completions_tool_arguments_are_assembled_before_execution():
    requests=[]
    def server(request):
        requests.append(json.loads(request.content))
        assert request.url.path=='/v1/chat/completions'
        assert request.headers['authorization']=='Bearer private-test-key'
        return httpx.Response(200,headers={'content-type':'text/event-stream'},text=sse(
            {'id':'r','choices':[{'index':0,'delta':{'tool_calls':[{'index':0,'id':'call-1','type':'function','function':{'name':'inspect_directory','arguments':'{"path":'}}]},'finish_reason':None}]},
            {'id':'r','choices':[{'index':0,'delta':{'tool_calls':[{'index':0,'function':{'arguments':'"."}'}}]},'finish_reason':None}]},
            {'id':'r','choices':[{'index':0,'delta':{},'finish_reason':'tool_calls'}]},'[DONE]'))
    answer=generate(model('chat_completions',server),[],tools=[{'name':'inspect_directory','description':'read','parameters':{'type':'object','properties':{'path':{'type':'string'}}}}])
    assert answer['stopReason']=='toolUse'
    assert answer['content'][0] == {
        'type':'toolCall','id':'call-1','name':'inspect_directory','arguments':{'path':'.'},
    }
    assert requests[0]['tools'][0]['function']['name']=='inspect_directory'


def test_chat_completion_result_is_returned_to_same_model_then_streamed():
    def server(request):
        body=json.loads(request.content)
        assert body['messages'][-1]=={'role':'tool','tool_call_id':'c1','content':'{"free": 8}'}
        assert body['messages'][-2]['tool_calls'][0]['function']['name']=='list_drives'
        return httpx.Response(200,headers={'content-type':'text/event-stream'},text=sse(
            {'id':'r','choices':[{'index':0,'delta':{'content':'free '},'finish_reason':None}]},
            {'id':'r','choices':[{'index':0,'delta':{'content':'8'},'finish_reason':'stop'}]},'[DONE]'))
    msgs=[{'role':'user','content':'disk'},
          {'role':'assistant','content':[{'type':'toolCall','id':'c1','name':'list_drives','arguments':{}}]},
          {'role':'toolResult','toolCallId':'c1','toolName':'list_drives',
           'content':[{'type':'text','text':'{"free": 8}'}]}]
    out = []
    answer = generate(model('chat_completions',server),out,msgs)
    assert ''.join(out)=='free 8'
    assert answer['content']==[{'type':'text','text':'free 8'}]


def test_responses_api_uses_terminal_response_and_preserves_tool_identity():
    def server(request):
        payload=json.loads(request.content)
        assert request.url.path=='/v1/responses'
        assert payload['store'] is False and payload['stream'] is True
        return httpx.Response(200,headers={'content-type':'text/event-stream'},text=sse(
            {'type':'response.created','response':{'id':'r1'}},
            {'type':'response.completed','response':{'id':'r1','status':'completed','output':[
                {'type':'function_call','id':'fc1','call_id':'tool1','name':'list_drives','arguments':'{}'}]}}))
    answer=generate(model('responses',server),[])
    assert answer['stopReason']=='toolUse'
    assert answer['content'][0]['id']=='tool1'
    assert answer['_responses_output'][0]['id']=='fc1'


def test_responses_followup_keeps_original_function_output_and_reasoning_items():
    def server(request):
        body=json.loads(request.content)
        assert body['input'][-1] == {
            'type':'function_call_output','call_id':'tool1','output':'{"ok":true}',
        }
        assert body['input'][1]['type']=='reasoning'
        return httpx.Response(200,headers={'content-type':'text/event-stream'},text=sse(
            {'type':'response.output_text.delta','delta':'done'},
            {'type':'response.completed','response':{'id':'r','status':'completed','output':[
                {'type':'message','role':'assistant','content':[{'type':'output_text','text':'done'}]}]}}))
    msgs=[{'role':'user','content':'go'},{'role':'assistant','content':[], '_responses_output':[
        {'type':'reasoning','encrypted_content':'opaque'},{'type':'function_call','call_id':'tool1','name':'list_drives','arguments':'{}'}]},
        {'role':'toolResult','toolCallId':'tool1','content':[{'type':'text','text':'{"ok":true}'}]}]
    out = []
    generate(model('responses',server),out,msgs)
    assert out == ['done']


def test_deepseek_anthropic_gateway_uses_documented_v1_messages():
    requests = []
    def server(request):
        requests.append(request)
        assert request.url.path == "/anthropic/v1/messages"
        assert request.headers["x-api-key"] == "private-test-key"
        assert "authorization" not in request.headers
        body = json.loads(request.content)
        assert body["model"] == "deepseek-v4-flash"
        assert body["stream"] is True
        return httpx.Response(200,headers={"content-type":"text/event-stream"},text=sse(
            {"type":"message_start","message":{"id":"msg","role":"assistant"}},
            {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}},
            {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"OK"}},
            {"type":"content_block_stop","index":0},
            {"type":"message_delta","delta":{"stop_reason":"end_turn"}},
            {"type":"message_stop"},
        ))
    worker=ApiChatModel(settings={
        "api_protocol":"anthropic_messages",
        "base_url":"https://api.deepseek.com/anthropic",
        "model":"deepseek-v4-flash",
    },api_key="private-test-key",transport=httpx.MockTransport(server))
    deltas=[]
    result=worker.generate(
        workspace=".",model="api/deepseek-v4-flash",system="Reply OK",
        messages=[{"role":"user","content":"Ping"}],tools=[],on_delta=deltas.append,
    )
    assert len(requests)==1
    assert result["stopReason"]=="stop"
    assert "".join(deltas)=="OK"


def test_deepseek_responses_gateway_uses_root_responses_path():
    requests=[]
    def server(request):
        requests.append(request)
        assert request.url.path=="/responses"
        assert request.headers["authorization"]=="Bearer private-test-key"
        return httpx.Response(200,headers={"content-type":"text/event-stream"},text=sse(
            {"type":"response.created","response":{"id":"r1"}},
            {"type":"response.completed","response":{"id":"r1","status":"completed",
                "output":[{"type":"message","content":[{"type":"output_text","text":"OK"}]}]}},
        ))
    worker=ApiChatModel(settings={
        "api_protocol":"responses",
        "base_url":"https://api.deepseek.com",
        "model":"deepseek-v4-flash",
    },api_key="private-test-key",transport=httpx.MockTransport(server))
    result=worker.generate(workspace=".",model="api/deepseek-v4-flash",
        system="Reply OK",messages=[{"role":"user","content":"Ping"}],
        tools=[],on_delta=lambda _:None)
    assert result["stopReason"]=="stop" and len(requests)==1


def test_saving_deepseek_protocol_mismatch_fails_without_overwriting_settings(tmp_path):
    from roagent.chat_credentials import ChatCredentials, CredentialError

    config = ChatCredentials(tmp_path / "settings")
    initial = config.update(model="deepseek-v4-flash",
        base_url="https://api.deepseek.com/anthropic",
        api_protocol="anthropic_messages")
    assert initial["api_protocol"] == "anthropic_messages"
    with pytest.raises(CredentialError, match="DeepSeek"):
        config.update(api_protocol="responses")
    assert config.get_settings()["api_protocol"] == "anthropic_messages"
    with pytest.raises(CredentialError, match="DeepSeek"):
        config.update(base_url="https://api.deepseek.com")
    assert config.get_settings()["base_url"] == "https://api.deepseek.com/anthropic"


def test_protocol_route_mismatch_refused_before_any_network_request():
    from roagent.chat_credentials import CredentialError

    for base,protocol in [
        ("https://api.deepseek.com/anthropic","responses"),
        ("https://api.deepseek.com/anthropic","chat_completions"),
        ("https://api.deepseek.com","anthropic_messages"),
        ("https://api.openai.com/v1","anthropic_messages"),
    ]:
        requests=[]
        worker=ApiChatModel(settings={
            "api_protocol":protocol,"base_url":base,
            "model":"deepseek-v4-flash",
        },api_key="private-test-key",transport=httpx.MockTransport(
            lambda request, received=requests:
            received.append(request) or httpx.Response(200)))
        with pytest.raises((ProviderError,CredentialError)) as caught:
            worker.generate(workspace=".",model="api/deepseek-v4-flash",
                system="Ping",messages=[{"role":"user","content":"Ping"}],
                tools=[],on_delta=lambda _:None)
        assert not requests
        if isinstance(caught.value,ProviderError):
            assert caught.value.code=="protocol_mismatch"


def test_anthropic_messages_stream_and_tool_blocks():
    def server(request):
        body=json.loads(request.content)
        assert request.url.path=='/v1/messages'
        assert body['tools'][0]['input_schema']['type']=='object'
        return httpx.Response(200,headers={'content-type':'text/event-stream'},text=sse(
            {'type':'message_start','message':{'id':'m'}},
            {'type':'content_block_start','index':0,'content_block':{'type':'tool_use','id':'t1','name':'list_drives','input':{}}},
            {'type':'content_block_delta','index':0,'delta':{'type':'input_json_delta','partial_json':'{}'}},
            {'type':'content_block_stop','index':0},
            {'type':'message_delta','delta':{'stop_reason':'tool_use'}},
            {'type':'message_stop'}))
    result=generate(model('anthropic_messages',server),[],tools=[{'name':'list_drives','description':'read','parameters':{'type':'object','properties':{}}}])
    assert result['content'][0]['id']=='t1' and result['stopReason']=='toolUse'


@pytest.mark.parametrize('protocol,event',[('chat_completions',{'choices':[{'index':0,'delta':{'content':'partial'},'finish_reason':None}]}),('responses',{'type':'response.output_text.delta','delta':'partial'})])
def test_lost_terminal_is_unknown_and_never_retried(protocol,event):
    calls=[]
    def server(request):
        calls.append(request)
        return httpx.Response(200,headers={'content-type':'text/event-stream'},text=sse(event))
    chunks=[]
    with pytest.raises(ProviderOutcomeUnknown):
        generate(model(protocol,server),chunks)
    assert chunks==['partial'] and len(calls)==1


@pytest.mark.parametrize('status,code',[(401,'authentication_failed'),(429,'rate_limited'),(500,'network_unavailable'),(302,'provider_unavailable')])
def test_http_failures_never_expose_upstream_errors_or_follow_redirects(status,code):
    calls=[]
    def server(request):
        calls.append(request)
        return httpx.Response(
            status, headers={'location':'https://other.example/'}, text='private-test-key secret',
        )
    with pytest.raises(ProviderError) as caught:
        generate(model('responses',server),[])
    assert caught.value.code==code and 'private-test-key' not in str(caught.value)
    assert len(calls)==1


@pytest.mark.parametrize("event,expected", [
    (
        {"type": "response.failed", "response": {
            "status": "failed",
            "error": {"code": "insufficient_quota", "message": "secret billing details"},
        }}, "quota_exceeded",
    ),
    (
        {"type": "response.failed", "response": {
            "status": "failed", "error": {"code": "model_not_found"},
        }}, "provider_unavailable",
    ),
    (
        {"type": "response.failed", "response": {
            "status": "failed", "error": {"code": "server_error"},
        }}, "network_unavailable",
    ),
    (
        {"type": "response.failed", "response": {
            "status": "failed", "error": {
                "code": "credit_balance_exhausted", "type": "insufficient_quota",
            },
        }}, "quota_exceeded",
    ),
    (
        {"type": "response.failed", "response": {
            "status": "failed", "error": {
                "code": "organization_spend_limit_exceeded",
            },
        }}, "quota_exceeded",
    ),
    (
        {"type": "response.failed", "response": {
            "status": "failed", "error": {
                "code": "unrecognized_limit", "type": "insufficient_quota",
            },
        }}, "quota_exceeded",
    ),
    (
        {"type": "response.incomplete", "response": {
            "status": "incomplete", "incomplete_details": {
                "reason": "max_output_tokens",
            },
        }}, "budget_exceeded",
    ),
    (
        {"type": "error", "code": "invalid_api_key", "message": "secret"},
        "authentication_failed",
    ),
])
def test_stream_failure_preserves_safe_diagnostic_code_without_upstream_secrets(
    event, expected,
):
    def server(_):
        return httpx.Response(
            200, headers={"content-type": "text/event-stream"},
            text=sse(event),
        )

    with pytest.raises(ProviderError) as caught:
        generate(model("responses", server), [])
    assert caught.value.code == expected
    assert "secret" not in str(caught.value)


def test_absent_key_is_not_an_authenticated_sdk_fallback():
    calls=[]
    with pytest.raises(ProviderError):
        generate(model('responses',lambda r:calls.append(r),key=None),[])
    assert calls==[]
