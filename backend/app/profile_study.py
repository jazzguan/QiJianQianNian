"""Anonymous A/B teaching study with fixed scoring and resumable stages."""

import secrets
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import storage
from .profile_catalog import catalogue


router = APIRouter(prefix='/api/profiles/study', tags=['形制教学实验'])
LEARNING_SECONDS = 20 * 60
QUESTIONS = (
    ('一件瓶子通高 24 厘米，最大腹径 12 厘米，高腹比是多少？', ['0.5', '2.0', '12.0'], 1),
    ('最大腹径出现在器高的 70%，这说明腹部最宽处在哪里？', ['靠上', '靠下', '足底'], 0),
    ('两件器物器高相同，高腹比更大的器物通常显得怎样？', ['更敦实', '更修长', '同样宽'], 1),
    ('要确认扁壶的厚度，正面图之外优先补什么？', ['同一张正面的放大图', '背景照片', '90° 侧面图'], 2),
    ('要比较两件器物的肩线，哪种方法最直接？', ['叠加同一器高的外剖面', '比较文件大小', '比较底色'], 0),
    ('馆藏编目为宋，另一个轮廓相似的器物可能属于什么时代？', ['必定也是宋', '可能来自其他时代', '只可能来自明代'], 1),
)
SUS_ITEMS = [
    '我愿意经常使用这套系统。', '我觉得这套系统过于复杂。', '我觉得这套系统容易使用。',
    '我需要技术人员的帮助才能使用这套系统。', '我觉得这套系统的各项功能衔接良好。',
    '我觉得这套系统有太多不一致之处。', '大多数人可以很快学会使用这套系统。',
    '我觉得使用这套系统很费劲。', '使用这套系统时我有信心。', '使用前我需要先学很多东西。',
]


class Answers(BaseModel):
    choices: list[int] = Field(min_length=1, max_length=10)


def _record(db, token):
    row = db.execute('SELECT * FROM profile_study WHERE token=?', (token,)).fetchone()
    if row is None:
        raise HTTPException(404, '学习实验记录不存在')
    return row


@router.post('/start')
def start_study():
    storage.initialize()
    token = secrets.token_urlsafe(24)
    with storage.connect() as db:
        cohort = secrets.choice(('A', 'B'))
        db.execute('INSERT INTO profile_study(token,cohort,stage,created) VALUES(?,?,?,?)', (token, cohort, 'pre', time.time()))
    return {'token': token}


@router.get('/{token}')
def study_state(token: str):
    storage.initialize()
    with storage.connect() as db:
        row = _record(db, token)
    stage = row['stage']
    if stage in {'pre', 'post'}:
        questions = QUESTIONS if stage == 'pre' else reversed(QUESTIONS)
        return {'stage': stage, 'questions': [{'prompt': prompt, 'options': options} for prompt, options, _ in questions]}
    if stage == 'learn':
        collect = catalogue()
        keys = [key for key in ('cma-140168', 'cma-76524', 'cma-134979') if key in collect.records]
        return {'stage': stage, 'secondsLeft': max(0, round(row['learning_started'] + LEARNING_SECONDS - time.time())),
                'items': [{'item': collect.summary(key), 'profile': collect.records[key][1] if row['cohort'] == 'B' else None} for key in keys]}
    if stage == 'sus':
        return {'stage': stage, 'sus': SUS_ITEMS}
    return {'stage': stage, 'result': {'pre': row['pre'], 'post': row['post'], 'total': len(QUESTIONS), 'sus': row['sus']}}


@router.post('/{token}/continue')
def end_study_learning(token: str):
    storage.initialize()
    with storage.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = _record(db, token)
        if row['stage'] != 'learn' or time.time() - row['learning_started'] < LEARNING_SECONDS - 1:
            raise HTTPException(409, '请完成规定的学习时间')
        db.execute("UPDATE profile_study SET stage='post' WHERE token=?", (token,))
    return {'stage': 'post'}


@router.post('/{token}/answers')
def study_answers(token: str, payload: Answers):
    storage.initialize()
    values = payload.choices
    with storage.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = _record(db, token)
        now = time.time()
        stage = row['stage']
        if stage in {'pre', 'post'}:
            if len(values) != len(QUESTIONS) or any(value < 0 or value > 2 for value in values):
                raise HTTPException(422, '请回答全部测验问题')
            order = QUESTIONS if stage == 'pre' else tuple(reversed(QUESTIONS))
            score = sum(value == item[2] for value, item in zip(values, order))
            if stage == 'pre':
                db.execute("UPDATE profile_study SET pre=?,stage='learn',learning_started=? WHERE token=?", (score, now, token))
                return {'stage': 'learn'}
            next_stage = 'sus' if row['cohort'] == 'B' else 'completed'
            db.execute('UPDATE profile_study SET post=?,stage=?,completed=? WHERE token=?',
                       (score, next_stage, now if next_stage == 'completed' else None, token))
            return {'stage': next_stage}
        if stage == 'sus':
            if len(values) != 10 or any(value < 1 or value > 5 for value in values):
                raise HTTPException(422, '请为每项选择 1 到 5 分')
            score = sum(value - 1 if index % 2 == 0 else 5 - value for index, value in enumerate(values)) * 2.5
            db.execute("UPDATE profile_study SET sus=?,stage='completed',completed=? WHERE token=?", (score, now, token))
            return {'stage': 'completed'}
        raise HTTPException(409, '当前阶段不能提交问卷')
