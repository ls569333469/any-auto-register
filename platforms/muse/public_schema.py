"""Muse公开摘要的显式嵌套白名单，不改变内部状态判定器。"""
from math import isfinite

PUBLIC_PATHS = frozenset({
    '', '/', '/hatch/activation_statuses', '/hatch/age_verification/status',
    '/hatch/tos_status', '/hatch/viewer/profile', '/hatch/viewer/name',
    '/hatch/accept_tos', '/hatch/waitlist/join', '/hatch/wearables/link',
    '/hatch/lease_vm', '/hatch/vm_lease_attestation/challenge',
    '/hatch/refresh_access_token', '/hatch/auth/start', '/hatch/auth/send_otp',
    '/hatch/auth/confirm_otp', '/hatch/auth/register_completion',
    '/hatch/auth/save_account', '/hatch/auth/dbl_provision',
})


def fields(names):
    return {name: 'scalar' for name in names.split()}


ACCESS = fields('''age_verification waitlist geo_access terms activation hatch_access vm chat
    waitlist_device activation_state activation_label reason next_action repair terminal
    checked_at pending_reason query_error source observed_at recorded_at meta_ai_tos_accepted
    disclosure_version age_retries_left''')
ACCESS.update(repair_steps=['scalar'], age_methods=['scalar'], context=fields(
    'account_ref session_ref client egress_ip country'))
ACTIVATION = fields('''has_hatch_access has_cleared_acquisition invite_code_entry_available
    waitlist_available waitlist_status is_nda_required hatch_wearables_linked requires_name
    is_vm_type_selection_required ccv_status is_in_geoblocked_region is_tos_accepted
    has_completed_hatch_activation has_provisioned_vm type''')
ACTIVATION.update(retos='presence', age_verification_methods=['scalar'])
SNAPSHOT = fields('http_status has_credentials result_code registration activation_valid age_state')
SNAPSHOT.update(access=ACCESS, activation=ACTIVATION, errors=['scalar'])
SNAPSHOT.update(endpoint_http_statuses=fields('activation terms age'), endpoint_error_types=fields('terms age'))
VERDICT = fields('usable state')
VERDICT.update(blockers=['scalar'], actions=['scalar'])
OBSERVATION = fields('''path query_context checked_at time_utc response_received_at http_status
    outcome business_code evidence_ref evidence_status duration_ms retry_after''')
OBSERVATION.update(snapshot=ACCESS, connection=fields(
    'available diagnostic_failed http_version tls_version alpn source'),
    user_agent=fields('source adapter available matches_configured'))
EXIT = fields('phase outcome ip country checked_at source reason')
ACTION = fields('''id action step status outcome http http_status ok dry_run writes error
    operation_id submitted_at finished_at need_manual note state account_sync account_id credentials_updated account_synced_at remote_request''')
REPAIR = fields('''attempt_id before after ok dry_run error need_manual note terminal need_cdp
    outcome failed_step final_query_error precondition_changed''')
REPAIR.update(steps=[ACTION], planned_actions=['scalar'], preflight=ACTION)
BINDING = fields('''binding_version node_key installation_id android_user_id package_name
    app_version module_version identity_observed_at binding_state''')
DIAGNOSTICS = fields('schema_version')
DIAGNOSTICS.update(
    last_check={'checked_at': 'scalar', 'endpoints': [OBSERVATION]},
    last_valid_snapshot=[{**OBSERVATION, 'stale': 'scalar', 'snapshot': (SNAPSHOT, ACCESS)}],
    access=ACCESS, vm=fields('allocation wake connection'), usability=fields('state checked_at'),
    next_action=fields('action state reason executable'))
RESULT = fields('''schema_version executor execution_mode email task_id attempt_id account_id
    device_id waterfall_id journal_installation_id installation_id abra_user_id frl_account_id
    server_account_id execution registration credentials persistence stage result_code http_status
    recoverable retryable evidence_storage send_otp_region exit_consistency created_at updated_at
    profile_source refresh_token_present activation_state activation_label vm_count vm_id vm_type
    expires_at vm_captured_at vm_name vm_auth_token_present attestation_challenge_source
    attestation_level attestation_sent attestation_evidence_length
    attestation_request_id''')
RESULT.update(
    execution_origin=fields('source batch_id attempt_no'),
    access=ACCESS, access_observations=[OBSERVATION], diagnostics=DIAGNOSTICS,
    runtime_binding=BINDING, activation_snapshot=ACTIVATION, diagnostic_snapshot=SNAPSHOT,
    activation_verdict=VERDICT, token_refresh=ACTION, last_repair=REPAIR, action_intents=[ACTION],
    error=fields('stage http_status server_type message'),
    region_sources=fields('send_otp register_completion network_country'),
    registration_exit=EXIT, exit_observations=[EXIT], required_interactions=['scalar'],
    interaction_requirements=[fields('kind phase status reason')],
    # 服务端 challenge 的固定形状（键名/类型/长度），不含 nonce、证书或令牌原值。
    confirm_otp_diagnostic={
        'present_keys': ['scalar'], 'attestation_keys': ['scalar'],
        'attestation_request_present': 'scalar', 'attestation_request_shape': 'scalar',
        'length_attestation_request': 'scalar',
        'scalar_type': 'scalar', 'scalar_kind': 'scalar', 'scalar_attestation_type': 'scalar',
        'scalar_algorithm': 'scalar', 'scalar_version': 'scalar', 'scalar_format': 'scalar',
        'scalar_method': 'scalar', 'scalar_provider': 'scalar', 'scalar_mode': 'scalar',
        'length_nonce': 'scalar', 'length_challenge': 'scalar', 'length_payload': 'scalar',
        'length_certificate_chain': 'scalar', 'length_key_alias': 'scalar'},
    profile_validation=fields('''source birthdate_format age_years submitted_matches_snapshot
        prepared_matches_snapshot'''),
    terms_confirmation=fields('status presentation item_count accepted_count'),
    client_context={**fields('''runtime transport attestation_mode attestation_available attestation_provenance identity_injected user_agent_source
        installation_scope native_tigon android_device_signals proxy_policy'''),
        'supported_interactions': ['scalar']},
    user_agent_observations=[fields('stage source adapter available matches_configured')],
    muse_profile=fields('first_name last_name birthdate'),
    muse_first_name='scalar', muse_last_name='scalar', muse_birthdate='scalar',
    vm=fields('vm_name vm_id vm_type expires_at'))
EXTRA = fields('''muse_attempt_id mail_service_id mail_service_name mail_service_type
    mailbox_provider mailbox_service_id''')
EXTRA['muse_result'] = RESULT

_OMIT = object()


def _project(value, schema):
    if value is None:
        return None
    if schema == 'presence':
        # E8只需要判断retos是否存在；不公开条款句柄或正文。
        return {}
    if schema == 'scalar':
        if type(value) in (str, bool, int) or type(value) is float and isfinite(value):
            return value
        return _OMIT
    if isinstance(schema, list):
        if not isinstance(value, list):
            return _OMIT
        items = [_project(item, schema[0]) for item in value]
        return [item for item in items if item is not _OMIT]
    if isinstance(schema, tuple):
        candidates = [_project(value, candidate) for candidate in schema]
        valid = [item for item in candidates if isinstance(item, dict)]
        return max(valid, key=len) if valid else _OMIT
    if not isinstance(value, dict):
        return _OMIT
    output = {}
    for key, item in value.items():
        if key not in schema:
            continue
        projected = _project(item, schema[key])
        if projected is not _OMIT:
            output[key] = projected
    return output


def result_projection(value):
    """未知字段只进入私有证据，不通过已有公共字段旁路输出。"""
    projected = _project(value, RESULT)
    return projected if isinstance(projected, dict) else {}


def extra_projection(value):
    projected = _project(value, EXTRA)
    return projected if isinstance(projected, dict) else {}
