"""Second-start and longshot-pattern candidate features.

Raw signals for '変わり身' (second-start improvement) patterns observed in
 Dirt maiden longshots: gate changes, body-weight loss, best-last-3f near
misses, and result-page remarks (出遅れ etc.). The model decides which
combinations matter; features are intentionally left unthresholded.
"""

from .common import (
    FeatureContext,
    normalized_gate_position,
)

_DELAY_KEYWORDS = ('出遅', '出脚')

SECOND_START_FEATURE_NAMES = [
    'prev_gate_position',
    'gate_change',
    'gate_change_abs',
    'gate_change_inner_to_outer',
    'gate_change_outer_to_inner',
    'prev_l3f_rank_1st',
    'prev_l3f1_finish_4_8',
    'prev_l3f1_margin',
    'prev_delay_best_l3f',
    'dirt_2nd_prev_delay_best_l3f',
    'recent_3_delay_best_l3f_count',
    'prev_bikou_delay',
    'recent_3_bikou_delay_count',
    'recent_3_bikou_any_count',
    'career2_weight_vs_prev',
    'career2_weight_drop',
    'career2_dirt_2nd',
    'career2_gate_moved',
    'career2_gate_inner',
    'dirt_2nd_finish_improved',
    'dirt_2nd_weight_drop',
    'shortening_2nd_front',
    'shortening_2nd_gate_inner',
]


def _is_delay(bikou):
    return isinstance(bikou, str) and any(k in bikou for k in _DELAY_KEYWORDS)


def _num(value):
    return value if isinstance(value, (int, float)) else None


def add_second_start_features(features, ctx: FeatureContext):
    history = ctx.race_history
    prev = history[0] if history else {}
    prev2 = history[1] if len(history) > 1 else {}

    # --- gate change (normalized 0=inner .. 1=outer) ---
    target_pos = normalized_gate_position(ctx.target_gate, ctx.target_field_size)
    prev_pos = normalized_gate_position(prev.get('gate'), prev.get('field_size'))
    if target_pos is not None and prev_pos is not None:
        change = target_pos - prev_pos
        features['prev_gate_position'] = prev_pos
        features['gate_change'] = change
        features['gate_change_abs'] = abs(change)
        features['gate_change_inner_to_outer'] = int(change > 0)
        features['gate_change_outer_to_inner'] = int(change < 0)
    else:
        features['prev_gate_position'] = prev_pos
        features['gate_change'] = None
        features['gate_change_abs'] = None
        features['gate_change_inner_to_outer'] = None
        features['gate_change_outer_to_inner'] = None

    recent3 = history[:3]

    # --- previous race: best last-3f near miss ---
    prev_l3f_rank = _num(prev.get('last_3f_rank'))
    prev_finish = _num(prev.get('finish_position'))
    prev_margin = _num(prev.get('margin'))
    features['prev_l3f_rank_1st'] = (
        int(prev_l3f_rank == 1) if prev_l3f_rank is not None else None
    )
    features['prev_l3f1_finish_4_8'] = (
        int(prev_l3f_rank == 1 and prev_finish is not None and 4 <= prev_finish <= 8)
        if prev_l3f_rank is not None else None
    )
    features['prev_l3f1_margin'] = (
        prev_margin if prev_l3f_rank == 1 else None
    )

    # 出遅れたのに上がり最速 = スタート不利を差し切る脚を持つ示唆
    prev_is_delay = _is_delay(prev.get('bikou')) if prev else False
    features['prev_delay_best_l3f'] = (
        int(prev_is_delay and prev_l3f_rank == 1)
        if prev_l3f_rank is not None else None
    )
    features['recent_3_delay_best_l3f_count'] = (
        sum(
            1 for r in recent3
            if _is_delay(r.get('bikou'))
            and isinstance(r.get('last_3f_rank'), (int, float))
            and r['last_3f_rank'] == 1
        ) if recent3 else 0
    )

    # --- result-page remarks (出遅れ/出脚鈍い) ---
    features['prev_bikou_delay'] = (
        int(_is_delay(prev.get('bikou'))) if prev else None
    )
    features['recent_3_bikou_delay_count'] = (
        sum(1 for r in recent3 if _is_delay(r.get('bikou'))) if recent3 else 0
    )
    features['recent_3_bikou_any_count'] = (
        sum(1 for r in recent3 if r.get('bikou')) if recent3 else 0
    )

    # --- second-start interactions ---
    total_races = features.get('total_races')
    is_career2 = total_races == 1
    weight_vs_prev = _num(features.get('weight_vs_prev'))
    weight_delta = _num(features.get('horse_weight_delta'))
    is_dirt_2nd = features.get('is_dirt_2nd') == 1
    is_shortening_2nd = features.get('is_shortening_2nd') == 1
    features['dirt_2nd_prev_delay_best_l3f'] = int(
        is_dirt_2nd and features.get('prev_delay_best_l3f') == 1
    )
    prev_passing_first = _num(features.get('prev_passing_first'))
    gate_outer_to_inner = features.get('gate_change_outer_to_inner') == 1

    if is_career2:
        features['career2_weight_vs_prev'] = weight_vs_prev
        features['career2_weight_drop'] = (
            int(weight_vs_prev is not None and weight_vs_prev < 0)
            if weight_vs_prev is not None else None
        )
        features['career2_dirt_2nd'] = int(is_dirt_2nd)
        features['career2_gate_moved'] = (
            int(features.get('gate_change') not in (None, 0))
            if features.get('gate_change') is not None else None
        )
        features['career2_gate_inner'] = (
            int(gate_outer_to_inner) if features.get('gate_change_outer_to_inner') is not None else None
        )
    else:
        for name in (
            'career2_weight_vs_prev', 'career2_weight_drop',
            'career2_dirt_2nd', 'career2_gate_moved', 'career2_gate_inner',
        ):
            features[name] = None

    prev2_finish = _num(prev2.get('finish_position'))
    features['dirt_2nd_finish_improved'] = (
        int(is_dirt_2nd and prev_finish is not None and prev2_finish is not None
            and prev_finish < prev2_finish)
        if is_dirt_2nd else (0 if features.get('is_dirt_2nd') == 0 else None)
    )
    features['dirt_2nd_weight_drop'] = (
        int(is_dirt_2nd and weight_delta is not None and weight_delta < 0)
        if is_dirt_2nd else (0 if features.get('is_dirt_2nd') == 0 else None)
    )
    features['shortening_2nd_front'] = (
        int(is_shortening_2nd and prev_passing_first is not None and prev_passing_first <= 3)
        if is_shortening_2nd else (
            0 if features.get('is_shortening_2nd') == 0 else None
        )
    )
    features['shortening_2nd_gate_inner'] = (
        int(is_shortening_2nd and gate_outer_to_inner)
        if is_shortening_2nd else (
            0 if features.get('is_shortening_2nd') == 0 else None
        )
    )
