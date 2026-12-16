"""结题演示数据种子：把开发期 demo 账号整理为署名演示账号，并补齐收藏/学习记录。

用法（backend 目录下）：
    python seed_demo.py
幂等：重复运行只刷新密码与学习记录，不会重复堆叠。
"""
import hashlib
import json
import secrets
import sqlite3
import time
from pathlib import Path

DATA = Path(__file__).resolve().parent / 'data'
DB = DATA / 'app.sqlite3'
USERNAME = '管锦泽'
PASSWORD = 'qjqn2026demo'


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac('sha256', password.encode(), salt.encode(), 310000).hex()
    return f'{salt}:{digest}'


def main():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    row = db.execute("SELECT id FROM users WHERE username='demo'").fetchone()
    if row:
        uid = row['id']
        db.execute('UPDATE users SET username=?, password=? WHERE id=?',
                   (USERNAME, password_hash(PASSWORD), uid))
    else:
        row = db.execute('SELECT id FROM users WHERE username=?', (USERNAME,)).fetchone()
        if row:
            uid = row['id']
            db.execute('UPDATE users SET password=? WHERE id=?', (password_hash(PASSWORD), uid))
        else:
            raise SystemExit('找不到 demo 账号，请先运行一次平台注册')

    tasks = [dict(r) for r in db.execute(
        'SELECT id, data FROM reconstructions WHERE owner_id=? ORDER BY created DESC', (uid,))]
    print(f'账号 {USERNAME}：{len(tasks)} 个重建任务')

    # 收藏四个有代表性的任务（Agent 流水线 / 测量轨 / 照片轨 / 高精度外部模型）
    db.execute('DELETE FROM saved_models WHERE user_id=?', (uid,))
    for t in tasks[:4]:
        db.execute('INSERT OR IGNORE INTO saved_models VALUES(?,?,?)', (uid, t['id'], time.time()))

    artifacts = json.loads((DATA / 'artifacts.json').read_text(encoding='utf-8'))
    by_id = {a['id']: a for a in artifacts}

    # 收藏与探索事件
    db.execute('DELETE FROM favorites WHERE user_id=?', (uid,))
    db.execute('DELETE FROM events WHERE user_id=?', (uid,))
    now = time.time()
    for aid in ['cma-119681', 'cma-311692', 'cma-154732']:
        db.execute('INSERT OR IGNORE INTO favorites VALUES(?,?,?)', (uid, aid, now - 86400))
    explore = ['cma-119681', 'cma-284746', 'cma-311692', 'cma-149955', 'cma-140168',
               'cma-122443', 'cma-154732', 'cma-94820']
    for i, aid in enumerate(explore):
        for kind, dur in [('explore', 150), ('compare', 60), ('ask', 45)]:
            db.execute('INSERT INTO events(user_id,artifact_id,kind,duration,created) VALUES(?,?,?,?,?)',
                       (uid, aid, kind, dur, now - 86400 * (7 - i)))

    # 学习记录：12 对 2 错，覆盖判断/工艺两类
    db.execute('DELETE FROM attempts WHERE user_id=?', (uid,))
    picks = artifacts[:7]
    n = 0
    for a in picks:
        db.execute('INSERT INTO attempts(user_id,task_id,answer,correct,feedback,created) VALUES(?,?,?,?,?,?)',
                   (uid, f'period:{a["id"]}', json.dumps(a['dynastyName'], ensure_ascii=False), 1,
                    a['history'][:120], now - 86400 * 6 + n * 3600))
        n += 1
    for a in picks[:5]:
        db.execute('INSERT INTO attempts(user_id,task_id,answer,correct,feedback,created) VALUES(?,?,?,?,?,?)',
                   (uid, f'craft:{a["id"]}', json.dumps(a['summary'], ensure_ascii=False), 1,
                    a['summary'][:120], now - 86400 * 5 + n * 3600))
        n += 1
    wrong = picks[0]
    db.execute('INSERT INTO attempts(user_id,task_id,answer,correct,feedback,created) VALUES(?,?,?,?,?,?)',
               (uid, f'period:{wrong["id"]}', json.dumps('元', ensure_ascii=False), 0,
                    '馆藏记录为宋代，注意磁州窑白地黑花的时代特征。', now - 86400 * 4))
    db.commit()
    done = db.execute('SELECT COUNT(DISTINCT task_id) FROM attempts WHERE user_id=? AND correct=1',
                      (uid,)).fetchone()[0]
    print(f'已收藏 {min(4, len(tasks))} 个模型；学习答对 {done} 题；探索 {len(explore)} 件器物')
    print(f'登录：{USERNAME} / {PASSWORD}')
    db.close()


if __name__ == '__main__':
    main()