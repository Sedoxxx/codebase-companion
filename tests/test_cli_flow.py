from companion import cli


def test_progress_is_metadata_only(capsys):
    cli._print_progress({'event': 'tool_result', 'step': 2, 'tool': 'read_lines',
                         'ok': True, 'new_lines': 4, 'observation': 'private-source'})
    captured = capsys.readouterr()
    assert 'Step 2: read_lines (ok), 4 new source lines' in captured.err
    assert 'private-source' not in captured.err
    assert captured.out == ''


def test_partial_result_lists_observed_sources_and_unknowns(tmp_path, capsys):
    source = tmp_path / 'module.py'
    source.write_text('first\nsecond\n')
    cli._print_result({'answer': 'Conditional proposal.', 'status': 'partial',
                       'stop_reason': 'cancelled', 'usage_complete': False,
                       'evidence': [['module.py', 1, 2], ['module.py', 1, 2], ['../outside.py', 1, 1]],
                       'totals': {'model_calls': 1, 'tool_calls': 1, 'input_tokens': 10,
                                  'output_tokens': 2, 'cost_usd': .001, 'latency_s': 1}},
                      tmp_path / 'trace.jsonl', tmp_path)
    output = capsys.readouterr().out
    assert output.count('module.py:1-2') == 1
    assert source.as_uri() + '#L1' in output
    assert (tmp_path.parent / 'outside.py').as_uri() not in output
    assert 'in-flight charges are unknown' in output
    assert 'status=partial' in output and 'Investigation is incomplete' in output
    assert 'semantic correctness has not been independently reviewed' in output
