from dataclasses import replace

import pytest

from app.live.staging.research_dataset import prepare_dataset, circuit_folds, label_windows
from app.live.staging.research_features import ResearchAuthority, archive_features
from app.live.staging.corpus import CorpusSample, load_sample
from test_replay_corpus import make_sample, ENV

FICTIONAL = ResearchAuthority(fictional_self_test=True)


def test_dataset_holds_out_whole_circuit_and_meeting(tmp_path):
    samples = [make_sample(tmp_path, n, seconds=30) for n in range(3)]
    dataset = prepare_dataset(samples, authority=FICTIONAL, confirm_private_authorization=True, env=ENV)
    assert dataset.fictional_self_test and dataset.examples
    for circuit, train, test in circuit_folds(dataset):
        assert {r.circuit_key for r in test} == {circuit}
        assert circuit not in {r.circuit_key for r in train}
        assert not ({r.session_key for r in train} & {r.session_key for r in test})
        assert all(r.target_time > r.anchor >= r.feature_start for r in test)


def test_label_future_within_same_driver_scope(tmp_path):
    sample = make_sample(tmp_path, 0)
    config, packets = load_sample(sample, confirm_private_authorization=True, env=ENV)
    series, windows = archive_features(config, packets, authority=FICTIONAL)
    examples = label_windows(config, sample.circuit_key, series, windows)
    first = examples[0]
    assert (first.target_time-first.anchor).total_seconds() == 1
    assert first.target_speed_kph == first.vector[0]+1
    assert all(r.target_time <= series[r.driver][-1].at for r in examples)


def test_training_authority_before_archive_read_and_group_alias_rejected(tmp_path):
    with pytest.raises(ValueError, match="training"):
        prepare_dataset([CorpusSample(n+1,tmp_path/f"missing-{n}") for n in range(3)], authority=ResearchAuthority(),
                        confirm_private_authorization=True, env=ENV)
    samples = [make_sample(tmp_path, n, seconds=30) for n in range(3)]
    dataset = prepare_dataset(samples, authority=FICTIONAL, confirm_private_authorization=True, env=ENV)
    modified = replace(dataset, examples=dataset.examples+(replace(dataset.examples[-1], circuit_key=999, driver=99),))
    with pytest.raises(ValueError):
        circuit_folds(modified)
