from types import SimpleNamespace

import pytest

from features import top3_context


@pytest.mark.parametrize(
    ('course', 'surface', 'distance', 'passing_order', 'expected'),
    [
        ('阪神', '芝', 1600, '1-1', 1),
        ('阪神', '芝', 1600, '2-1', 0),
        ('東京', '芝', 1600, '1-1', 0),
        ('阪神', 'ダート', 1600, '1-1', 0),
        ('阪神', '芝', 1800, '1-1', 0),
    ],
)
def test_prev_nige_hanshin_turf_1600_is_context_specific(
    monkeypatch, course, surface, distance, passing_order, expected
):
    monkeypatch.setattr(top3_context, 'get_race_style_entries', lambda: {})
    monkeypatch.setattr(top3_context, 'get_race_last3f_entries', lambda: {})
    features = {}
    context = SimpleNamespace(
        race_history=[
            {
                'horse_id': 'horse',
                'race_id': 'previous',
                'passing_order': passing_order,
                'field_size': 12,
                'finish_position': 1,
                'last_3f': None,
            }
        ],
        target_race_course=course,
        target_race_surface=surface,
        target_race_distance=distance,
    )

    top3_context.add_top3_context_features(features, context)

    assert features['prev_nige_hanshin_turf_1600'] == expected


def test_prev_nige_hanshin_turf_1600_is_zero_without_previous_race(
    monkeypatch,
):
    monkeypatch.setattr(top3_context, 'get_race_style_entries', lambda: {})
    monkeypatch.setattr(top3_context, 'get_race_last3f_entries', lambda: {})
    features = {}
    context = SimpleNamespace(
        race_history=[],
        target_race_course='阪神',
        target_race_surface='芝',
        target_race_distance=1600,
    )

    top3_context.add_top3_context_features(features, context)

    assert features['prev_nige_hanshin_turf_1600'] == 0
