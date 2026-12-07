"""Backtest for v2 models.

Retrains the needed division models on dataset samples whose race_date is
before the target race, then predicts top3 and win probabilities for the
target race field. Mirrors train_models_v2.py pools/params so backtest
results reflect the production v2 setup.
"""

import pickle
import re
import sqlite3

import lightgbm as lgb
import numpy as np

from backtest_race import get_actual_finishes, get_target_race_from_database
from feature_engineering import (
    NULL_AS_NAN_FEATURES,
    calculate_horse_features,
    get_horse_race_history,
    parse_date,
)
from predict_v2 import division_of
from train_models_by_condition import (
    prepare_features_for_model,
    split_indices_by_race_date,
)
from train_models_v2 import DIVISION_POOLS, MIN_SAMPLES, model_params

DATASET_FILE = 'dataset_v2.pkl'
DATASET_CACHE = None


def _load_dataset():
    global DATASET_CACHE
    if DATASET_CACHE is None:
        with open(DATASET_FILE, 'rb') as f:
            DATASET_CACHE = pickle.load(f)
    return DATASET_CACHE


def _select_pool_samples(samples, target_date, pools):
    """Return (samples, pool_name) using the first pool with enough data."""
    for pool_name, divisions in pools:
        wanted = set(divisions)
        selected = [
            s for s in samples
            if s['division'] in wanted and s['race_date'] < target_date
        ]
        if len(selected) >= MIN_SAMPLES:
            return selected, pool_name
    return None, None


def _train_target_model(X, y, race_ids, race_dates, params):
    """Train with temporal early stopping, then refit on all earlier data."""
    split = split_indices_by_race_date(race_ids, race_dates)
    tr = split['indices']['train']
    va = split['indices']['validation']

    train_data = lgb.Dataset(X[tr], label=y[tr])
    valid_data = lgb.Dataset(X[va], label=y[va], reference=train_data)
    valid_model = lgb.train(
        params,
        train_data,
        num_boost_round=1000,
        valid_sets=[valid_data],
        callbacks=[lgb.early_stopping(stopping_rounds=50, verbose=False)],
    )
    best_iteration = valid_model.best_iteration or 1000

    final_model = lgb.train(
        params,
        lgb.Dataset(X, label=y),
        num_boost_round=best_iteration,
    )
    return final_model, best_iteration


def _get_race_weights(race_id):
    """Return {horse_id: horse_weight} recorded for the target race."""
    conn = sqlite3.connect('horse_analysis.db')
    try:
        rows = conn.execute(
            'SELECT horse_id, horse_weight FROM horse_data_dtl WHERE race_id = ?',
            (str(race_id),),
        ).fetchall()
    finally:
        conn.close()
    return {
        str(horse_id): weight
        for horse_id, weight in rows
        if isinstance(weight, (int, float))
    }


def _compute_target_features(target_race, race_weights=None):
    """Compute v2 features for every horse in the target race."""
    parsed_date = parse_date(target_race['race_date'])
    if parsed_date is None:
        raise ValueError('race_date must be a valid YYYY/MM/DD date')
    target_date = parsed_date.strftime('%Y/%m/%d')

    try:
        distance = int(target_race['distance'])
        race_class = int(target_race['race_class'])
    except (KeyError, TypeError, ValueError):
        raise ValueError('distance and race_class must be integers') from None
    course = re.sub(r'[0-9]', '', str(target_race.get('course') or ''))
    surface = target_race.get('surface')
    if not course or surface not in ('芝', 'ダート'):
        raise ValueError('course or surface is invalid')
    if distance <= 0 or not 0 <= race_class <= 9:
        raise ValueError('distance or race_class is invalid')

    horses = target_race.get('horses')
    if not isinstance(horses, list) or not horses:
        raise ValueError('horses must be a non-empty list')
    field_size = target_race.get('field_size') or len(horses)

    field_gates = [horse.get('gate') for horse in horses]
    target_features = []
    horse_ids = []
    seen = set()

    # 同一レース名バイアス用: race_masterを優先し、無ければリクエスト値を使う
    target_race_name = None
    race_id_for_name = target_race.get('race_id')
    if race_id_for_name:
        try:
            from features.common import get_connection as get_analysis_connection
            name_conn = get_analysis_connection()
            try:
                row = name_conn.execute(
                    'SELECT race_name FROM race_master WHERE race_id = ?',
                    (str(race_id_for_name),),
                ).fetchone()
            finally:
                name_conn.close()
            if row:
                target_race_name = row[0]
        except Exception:
            pass
    if not target_race_name:
        target_race_name = target_race.get('race_name')

    for horse in horses:
        horse_id = str(horse.get('horse_id'))
        if not horse_id or horse_id in seen:
            raise ValueError(f'duplicate or missing horse_id: {horse_id}')
        seen.add(horse_id)
        history = get_horse_race_history(horse_id)
        features = calculate_horse_features(
            horse_id,
            history,
            parsed_date,
            distance,
            surface,
            course,
            race_class,
            target_gate=horse.get('gate'),
            target_field_size=field_size,
            target_horse_weight=(race_weights or {}).get(horse_id),
            field_gates=field_gates,
            target_race_name=target_race_name,
        )
        target_features.append(features)
        horse_ids.append(horse_id)
    from features.field_compare import add_field_compare_features
    add_field_compare_features(target_features)
    return target_date, race_class, target_features, horse_ids


def _features_to_matrix(features_list, feature_columns):
    """Align arbitrary feature dicts to the training column order."""
    rows = []
    for features in features_list:
        row = []
        for col in feature_columns:
            value = features.get(col)
            if value is None:
                row.append(np.nan if col in NULL_AS_NAN_FEATURES else 0.0)
            else:
                row.append(float(value))
        rows.append(row)
    return np.array(rows)


def backtest_race_v2(race_id, target_race=None):
    """Return v2-style predictions for a past race.

    Each row: horse_id, probability (top3, for compatibility),
    probability_top3, probability_win, actual_finish, features, ...
    """
    if target_race is None:
        target_race = get_target_race_from_database(str(race_id))
    if target_race is None:
        raise ValueError(f'Race {race_id} not found in database')
    target_race = dict(target_race)
    target_race.setdefault('race_id', str(race_id))

    target_date, race_class, target_features, horse_ids = (
        _compute_target_features(target_race, _get_race_weights(race_id))
    )
    division = division_of(race_class)
    if division is None:
        raise ValueError(f'race_class {race_class} has no v2 division')

    primary, fallback = DIVISION_POOLS[division]
    dataset = _load_dataset()
    samples = dataset['samples']
    selected, pool_name = _select_pool_samples(
        samples,
        target_date,
        (('primary', primary), ('fallback', fallback)),
    )
    if selected is None:
        raise ValueError(
            f'No earlier v2 training samples for race {race_id} '
            f'(division={division})'
        )

    _, feature_columns = prepare_features_for_model(
        [s['features'] for s in selected]
    )
    X = _features_to_matrix(
        [s['features'] for s in selected], feature_columns
    )
    race_ids = [s['race_id'] for s in selected]
    race_dates = [s['race_date'] for s in selected]
    params = model_params()

    models = {}
    for target_key, target_label in (
        ('target_top3', 'top3'),
        ('target_win', 'win'),
    ):
        y = np.array([s[target_key] for s in selected], dtype=int)
        if len(np.unique(y)) < 2:
            continue
        model, best_iteration = _train_target_model(
            X, y, race_ids, race_dates, params
        )
        models[target_label] = (model, best_iteration)

    X_target = _features_to_matrix(target_features, feature_columns)

    actual_finishes = get_actual_finishes(int(race_id), set(horse_ids))

    rows = []
    for index, (features, horse_id) in enumerate(
        zip(target_features, horse_ids)
    ):
        actual_finish = actual_finishes.get(horse_id)
        row = {
            'race_date': target_date,
            'race_id': str(race_id),
            'horse_id': horse_id,
            'actual_finish': actual_finish,
            'division': division,
            'pool': pool_name,
            'training_samples': len(selected),
            'training_through_date': max(race_dates),
            'features': features,
        }
        if features.get('total_races') == 0:
            row.update({
                'probability': None,
                'probability_top3': None,
                'probability_win': None,
                'excluded': True,
                'error': '初出走で過去データがないため、検証不可です。',
            })
        else:
            probs = {}
            for label, (model, best_iteration) in models.items():
                probs[label] = float(
                    model.predict(
                        X_target[index:index + 1],
                        num_iteration=best_iteration,
                    )[0]
                )
            from feature_engineering import (
                apply_course_winless_top3_penalty,
                apply_condition_win_stability_adjustment,
                apply_same_class_record_boost,
            )
            top3 = apply_course_winless_top3_penalty(
                probs.get('top3'), features
            ) if probs.get('top3') is not None else None
            if top3 is not None:
                top3 = apply_condition_win_stability_adjustment(top3, features)
                if division == 'condition':
                    top3 = apply_same_class_record_boost(top3, features)
            row.update({
                'probability': top3,
                'probability_top3': top3,
                'probability_win': probs.get('win'),
                'excluded': False,
                'error': None,
            })
        rows.append(row)

    rows.sort(
        key=lambda r: (r['probability'] is None, -(r['probability'] or 0))
    )
    return rows
