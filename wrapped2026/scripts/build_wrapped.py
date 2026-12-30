"""Recalculate Wrapped 2026 from the local Telegram export (stdlib only)."""
import collections
import base64
import datetime as dt
import json
from pathlib import Path
import re
import statistics
import unicodedata

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'переписки/result.json'
BOTS = {'user6767213217', 'user8744794727'}
ALIASES = {'Саша Шк21': 'Саша', 'сашенька': 'Саша', 'Саня Любимый': 'Александр', 'Frukt': 'Егор', 'Te Tam': 'Артем'}
AVATAR_FILES = {
    'Григорий': 'григорий.jpg', 'Адель': 'адель.jpg', 'Саша': 'Саша.jpg',
    'Анна Торопцева': 'аннаторопцева.jpg', 'алисса тесла': 'алиссатесла.jpg',
    'Артем': 'артем.jpg', 'Владислав': 'владислав.jpg', 'Александр': 'александр.jpg',
    'аня': 'аня.jpg', 'Егор': 'егорэ.jpg',
}


def text(message):
    value = message.get('text', '')
    return value if isinstance(value, str) else ''.join(
        part if isinstance(part, str) else part.get('text', '') for part in value)


def matcher(pattern):
    return re.compile(r'(?<![а-яёa-z0-9_])(?:' + pattern + r')(?![а-яёa-z0-9_])', re.I)


def build():
    export = json.loads(SOURCE.read_text())
    all_messages = [m for m in export['messages']
                    if m.get('type') == 'message' and m['date'].startswith('2026-')]
    messages = [m for m in all_messages if m.get('from_id') not in BOTS]
    lookup = {m['id']: m for m in messages}
    author = lambda m: ALIASES.get(m.get('from'), m.get('from', 'Без имени'))
    counts = collections.Counter(author(m) for m in messages)
    days = collections.Counter(m['date'][:10] for m in messages)
    months = collections.Counter(m['date'][:7] for m in messages)
    hours = collections.Counter(int(m['date'][11:13]) for m in messages)
    minutes = collections.Counter(m['date'][:16] for m in messages)
    word_counts = collections.Counter(w for m in messages for w in re.findall(r'[а-яё]+', text(m).lower()))
    reaction_counts = collections.Counter()
    received = collections.Counter()
    media = collections.Counter()
    media_authors = collections.defaultdict(collections.Counter)
    laughter_messages = [m for m in messages if any(
        len(word) >= 4 and set(word) == {'а', 'х'}
        for word in re.findall(r'[а-яё]+', text(m).lower()))]
    message_reactions = {}
    for m in messages:
        count = sum(r.get('count', 0) for r in m.get('reactions', []))
        message_reactions[m['id']] = count
        received[author(m)] += count
        for r in m.get('reactions', []):
            if r.get('emoji'):
                reaction_counts[r['emoji']] += r.get('count', 0)
        kind = m.get('media_type') or ('photo' if 'photo' in m else None)
        if kind:
            media[kind] += 1
            media_authors[kind][author(m)] += 1
    first, last = min(days), max(days)
    span = (dt.date.fromisoformat(last) - dt.date.fromisoformat(first)).days + 1
    streak = best_streak = 0
    for offset in range(span):
        day = (dt.date.fromisoformat(first) + dt.timedelta(days=offset)).isoformat()
        streak = streak + 1 if day in days else 0
        best_streak = max(best_streak, streak)
    # Text-only messages: a quoted line should stand on its own without missing media.
    text_only = [m for m in messages if text(m).strip() and not m.get('media_type')
                 and 'photo' not in m and not m.get('forwarded_from')]
    top_count = max(message_reactions[m['id']] for m in text_only)
    top_quotes = [m for m in text_only if message_reactions[m['id']] == top_count]
    curated_ids = [8998, 31842, 34753, 30089, 24814, 32013, 13986, 9781]
    quote = lambda m: {'text': text(m), 'author': author(m), 'reactions': message_reactions[m['id']]}
    profiles = []
    for spec in json.loads((ROOT / 'profiles.json').read_text()):
        name = spec['name']
        rows = [m for m in messages if author(m) == name]
        original_rows = [m for m in rows if not m.get('forwarded_from')]
        vocabulary = collections.Counter(word for m in original_rows
                                         for word in re.findall(r'[а-яё]+', text(m).lower()))
        sizes = [len(re.findall(r'[а-яёa-z0-9]+', text(m).lower())) for m in original_rows
                 if re.search(r'[а-яёa-z0-9]', text(m), re.I)]
        metric_spec = spec['metric']
        metric_kind = metric_spec['kind']
        if metric_kind == 'reactions':
            value = received[name]
        elif metric_kind == 'media':
            value = media_authors[metric_spec['media']][name]
        elif metric_kind == 'word':
            value = vocabulary[metric_spec['word']]
        elif metric_kind == 'short_share':
            value = round(sum(size <= 5 for size in sizes) / len(sizes) * 100, 1)
        elif metric_kind == 'reaction_rate':
            value = round(received[name] / len(rows) * 100, 1)
        elif metric_kind == 'median_words':
            value = statistics.median(sizes)
        else:
            raise ValueError(f'Unknown profile metric: {metric_kind}')
        source_quote = lookup[spec['quote_id']]
        assert author(source_quote) == name, f'Profile quote author mismatch: {name}'
        assert all(vocabulary[word] > 0 for word in spec['words']), f'Missing profile word: {name}'
        profiles.append({'name': name, 'title': spec['title'], 'description': spec['description'],
                         'words': [{'word': word, 'count': vocabulary[word]} for word in spec['words']],
                         'metric': {'value': value, 'label': metric_spec['label'], 'suffix': metric_spec.get('suffix', '')},
                         'quote': quote(source_quote)})
    dictionaries = json.loads((ROOT / 'wrapped-topics.json').read_text())
    topic_stats = []
    topic_ids = set()
    for spec in dictionaries['topics']:
        expression = matcher(spec['pattern'])
        hits = [m for m in messages if expression.search(text(m))]
        topic_ids.update(m['id'] for m in hits)
        topic_stats.append({'id': spec['id'], 'label': spec['label'],
                            'messages': len(hits), 'authors': len({m['from_id'] for m in hits}),
                            'triggers': spec['triggers']})
    subgroups = {
        'projects': r'проект(?!ор)[а-яё]*', 'checks': r'проверк[а-яё]*', 'deadlines': r'дедлайн[а-яё]*',
        'interviews': r'собес(?!едник)[а-яё]*|собеседован[а-яё]*', 'internships': r'стажир[а-яё]*|стажк[а-яё]*',
        'resumes': r'резюме', 'gpt': r'чатгпт|chatgpt|гпт|gpt', 'claude': r'claude|клод[а-яё]*',
        'neural': r'нейросет[а-яё]*|нейронк[а-яё]*', 'vibecoding': r'вайбкод[а-яё]*',
        'screen': r'кино|кинотеатр[а-яё]*|фильм[а-яё]*|сериал[а-яё]*|мультик[а-яё]*',
        'stage': r'театр[а-яё]*|спектакл[а-яё]*',
    }
    subgroup_counts = {key: sum(bool(matcher(pattern).search(text(m))) for m in messages)
                       for key, pattern in subgroups.items()}
    city_counts = []
    for city in dictionaries['cities']:
        expression = matcher(city['pattern'])
        city_counts.append({'name': city['name'], 'aliases': city['aliases'],
                            'messages': sum(bool(expression.search(text(m))) for m in messages)})
    questions = [m for m in messages if '?' in re.sub(r'https?://\S+|www\.\S+', '', text(m), flags=re.I)]
    lengths = [len(re.findall(r'[а-яёa-z0-9]+', text(m).lower())) for m in messages
               if re.search(r'[а-яёa-z0-9]', text(m), re.I)]
    insight_quote_ids = {'study': 18081, 'career': 33675, 'ai': 34141, 'culture': 28057,
                         'food': 35156, 'questions': 8998, 'warmth': 31009}
    avatar_folder = ROOT / 'avatars'
    avatar_paths = {unicodedata.normalize('NFC', p.name).casefold(): p
                    for p in avatar_folder.iterdir() if p.is_file()} if avatar_folder.exists() else {}
    avatars = {}
    for name in counts:
        filename = AVATAR_FILES.get(name, '')
        path = avatar_paths.get(unicodedata.normalize('NFC', filename).casefold())
        avatars[name] = ('data:image/jpeg;base64,' + base64.b64encode(path.read_bytes()).decode('ascii')) if path else None
    stats = {
        'year': 2026, 'chat': 'Реально нишевые',
        'period': {'first': first, 'last': last, 'calendar_days': span, 'active_days': len(days), 'longest_streak': best_streak},
        'total': len(messages), 'excluded_bot_messages': len(all_messages) - len(messages),
        'authors': [{'name': name, 'count': count, 'share': round(count / len(messages) * 100, 2), 'reactions': received[name]} for name, count in counts.most_common()],
        'avatars': avatars,
        'profiles': profiles,
        'months': [{'month': f'2026-{month:02d}', 'count': months[f'2026-{month:02d}']} for month in range(1, 13)],
        'hours': [hours[h] for h in range(24)],
        'peak_day': {'date': days.most_common(1)[0][0], 'count': days.most_common(1)[0][1]},
        'peak_minute': {'date': minutes.most_common(1)[0][0], 'count': minutes.most_common(1)[0][1]},
        'night_messages': sum(hours[h] for h in range(0, 6)),
        'media': dict(media),
        'media_leaders': {kind: {'author': ranks.most_common(1)[0][0], 'count': ranks.most_common(1)[0][1]} for kind, ranks in media_authors.items()},
        'reactions_total': sum(received.values()),
        'reactions': [{'emoji': emoji, 'count': count} for emoji, count in reaction_counts.most_common(5)],
        'reaction_leader': {'author': received.most_common(1)[0][0], 'count': received.most_common(1)[0][1]},
        'top_text_quotes': [quote(m) for m in top_quotes],
        'quotes': [quote(lookup[i]) for i in curated_ids],
        'words': {word: word_counts[word] for word in ['просто', 'бля', 'блять', 'пиздец', 'сука', 'спасибо', 'реально', 'хочу', 'проект']},
        'laughter': {'messages': len(laughter_messages), 'authors': len({m['from_id'] for m in laughter_messages})},
        'insights': {
            'topics': topic_stats, 'topic_covered_messages': len(topic_ids),
            'subgroups': subgroup_counts, 'cities': sorted(city_counts, key=lambda city: -city['messages']),
            'questions': {'messages': len(questions), 'authors': len({m['from_id'] for m in questions})},
            'text_profile': {'messages': len(lengths), 'median_words': statistics.median(lengths),
                             'up_to_five': sum(n <= 5 for n in lengths), 'single_word': sum(n == 1 for n in lengths)},
            'warmth': {word: word_counts[word] for word in ['спасибо', 'люблю', 'скучаю']},
            'quotes': {key: quote(lookup[value]) for key, value in insight_quote_ids.items()},
            'methodology': {
                'topics': 'Темы — попадания в выбранные словари, а не семантическая классификация всей переписки. Ищем целые слова или указанные основы с окончаниями, без учёта регистра. Одно сообщение считается один раз внутри каждой темы; между темами возможны пересечения. Учитываются подписи к медиа и пересланные тексты. Короткие ответы без ключевых слов не относятся к теме автоматически.',
                'cities': 'Посчитаны сообщения с названиями семи выбранных городов и перечисленными сокращениями, с учётом падежных форм существительных. Это упоминания, включая названия в пересланном тексте, а не реальные поездки или местонахождение участников.',
                'questions': 'Считаем сообщения, содержащие знак «?» после удаления ссылок http, https и www. Каждое сообщение учитывается один раз, независимо от числа знаков. Это признак текста, а не классификация смысла вопроса.',
                'text_profile': 'Длина текста — число последовательностей русских или латинских букв и цифр. Сообщения без таких последовательностей (например, только эмодзи или медиа без подписи) исключены. Подписи и пересланные тексты учитываются. Медиана не является средним арифметическим.',
            },
        },
        'methodology': 'Только сообщения 2026 года; служебные события и два бота (ChatLogixBot, statadele) исключены. Даты и часы — как в экспорте Telegram, без пересчёта часового пояса. Слова считаются по точной форме, без учёта регистра. Реакции — суммы count из выгрузки, включая пользовательские эмодзи; в топе эмодзи показаны только стандартные. Письменный смех — сообщения со словом длиной от четырёх кириллических букв, состоящим только из «а» и «х», с обеими буквами; каждое сообщение учитывается один раз. Медиа не транскрибировались. Топ цитат — непересланные текстовые сообщения без фото и медиа; подборка других цитат — редакционная.'
    }
    (ROOT / 'wrapped-stats.json').write_text(json.dumps(stats, ensure_ascii=False, indent=2) + '\n')
    target = ROOT / 'index.html'
    if target.exists():
        html = target.read_text()
        payload = json.dumps(stats, ensure_ascii=False).replace('<', '\\u003c')
        html, replacements = re.subn(r'(<script id="wrapped-data" type="application/json">).*?(</script>)', lambda m: m[1] + payload + m[2], html, flags=re.S)
        assert replacements == 1
        target.write_text(html)
    return stats


if __name__ == '__main__':
    result = build()
    print(json.dumps({key: result[key] for key in ['total', 'period', 'peak_day', 'peak_minute', 'media', 'laughter', 'reaction_leader', 'top_text_quotes', 'words']}, ensure_ascii=False, indent=2))
