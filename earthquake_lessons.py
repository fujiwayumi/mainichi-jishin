#!/usr/bin/env python3
"""
【海外地震の歴史・教訓 自動生成システム】
キャラ：AIナナ（earthquake_content.py と共通）
投稿先：まいにち地震ウォッチ（WordPress REST API）
実行：週3回（月・水・金）11:00 JST のコンテンツ記事ジョブ
     （earthquake_content.py）の最後に run_once() が呼ばれ、1回に1記事を投稿する
     ※GitHub App に workflows 権限がなくワークフローファイルを更新できないため、
       専用ジョブではなく既存ジョブへの相乗り方式を採用した

仕組み：
- 下記の LESSON_TOPICS（12本）を優先順に1本ずつ消費する
- 消費済みトピックは content_memory.json の "lessons_used_topic_ids" に記録し、
  重複投稿を防ぐ（ワークフローの既存 Save memory ステップがそのままコミットする）
- 12本を使い切ったら、記事は生成せず正常終了する（第2弾のネタ追加待ち）
- 投稿は earthquake_content.post_to_wordpress() を使うため、
  フェイルセーフ（エラー文言・本文500文字未満は公開しない）が必ず効く
"""

import os
import json
import re
import random
import requests
from datetime import datetime, timezone, timedelta

import earthquake_content as ec

CLAUDE_API_KEY = ec.CLAUDE_API_KEY
AMAZON_TAG = ec.AMAZON_TAG

# 教訓記事は「災害の教訓」カテゴリ（id=32）で投稿する。
# テーマ情報は earthquake_content の kyoukun テーマをそのまま使う
# （アイキャッチ・関連動画・Amazon商品リストも kyoukun 用が流用される）
THEME_INFO = next(t for t in ec.THEMES if t["id"] == "kyoukun")

MEMORY_FILE = "content_memory.json"  # 既存メモリと相乗りし、専用キーで教訓分を管理する

# ===================================================
# 📚 教訓トピック（12本・優先順）
# 数値（年代・マグニチュード・死者数）はUSGS等の公式記録ベース。
# 生成プロンプトには「ここに書かれた数値以外は使わない」ことを明示する。
# ===================================================
LESSON_TOPICS = [
{
"id": "cascadia-1700",
"name": "カスケード地震",
"year_label": "1700年",
"region": "北アメリカ西海岸（カスケード沈み込み帯）",
"magnitude": "M8.7〜9.2（推定）",
"deaths": "北米側の被害記録は乏しいが、津波が日本にも到達し被害の記録が残っている",
"facts": [
"1700年1月26日の夜に発生したと考えられている",
"北米では文字記録が残らなかったが、日本の古文書に「地震の揺れがないのに津波が来た」という記録が残り、発生日時の特定につながった（いわゆる「孤児の津波」）",
"津波は三陸沿岸や紀伊半島など日本各地に到達した",
"北米の先住民の間には、大地震と津波の言い伝えが残っている",
"地質調査（海底の地層や沈降の跡）からも巨大地震だったことが裏付けられている",
],
"japan_angle": "南海トラフ巨大地震と同じ「海溝型の巨大地震」であり、揺れを感じなくても遠くから津波が来ることがある点が、遠地津波への備えにつながる",
"title_hint": "カスケード地震（1700年）アメリカの大地震が、なぜ日本の津波記録に残ったのか",
"slug": "cascadia-earthquake-1700-lessons",
},
{
"id": "chile-1960",
"name": "チリ地震（バルディビア地震）",
"year_label": "1960年",
"region": "南アメリカ・チリ沖",
"magnitude": "M9.5（観測史上最大）",
"deaths": "約1,655人（諸説あり）",
"facts": [
"1960年5月22日に発生した、観測史上最大のマグニチュード9.5の地震",
"発生した津波は太平洋を渡り、約22〜24時間かけて日本に到達した",
"日本では死者・行方不明者142人の被害が出た（チリ地震津波）",
"ハワイでも津波で61人が亡くなった",
"震源から遠く離れた場所でも、津波は時間をかけて必ずやってくることを示した地震",
],
"japan_angle": "日本は太平洋に面しており、南米やアラスカなど遠方の地震でも津波が到達する。揺れを感じなくても津波警報・注意報を確認する習慣が教訓になる",
"title_hint": "チリ地震（1960年・M9.5）史上最大の地震の津波が、1日かけて日本に届いた話",
"slug": "chile-earthquake-1960-lessons",
},
{
"id": "alaska-1964",
"name": "アラスカ地震",
"year_label": "1964年",
"region": "アメリカ・アラスカ州南部",
"magnitude": "M9.2",
"deaths": "131人（多くが津波による）",
"facts": [
"1964年3月27日（聖金曜日）に発生したM9.2の巨大地震",
"揺れは約4分半も続いたとされる",
"アンカレッジのターナゲン高地では、軟らかい地層が崩れて住宅地が大規模に滑り落ちた（地滑り・液状化）",
"死者131人の多くは、地震そのものではなく津波によるものだった",
"この地震の研究から、プレートの沈み込みと巨大地震の関係の理解が大きく進んだ",
],
"japan_angle": "軟弱な地盤の上に作られた住宅地のリスクは、日本の埋立地や河川沿いの低地にも通じる。地盤の成り立ちを知ることが教訓になる",
"title_hint": "アラスカ地震（1964年・M9.2）4分半の揺れと地盤崩壊が教える、軟弱地盤の怖さ",
"slug": "alaska-earthquake-1964-lessons",
},
{
"id": "sumatra-2004",
"name": "スマトラ沖地震",
"year_label": "2004年",
"region": "インドネシア・スマトラ島沖（インド洋）",
"magnitude": "M9.1",
"deaths": "約22万8千人（14か国）",
"facts": [
"2004年12月26日に発生したM9.1の巨大地震と大津波",
"津波はインド洋全域に広がり、14か国で約22万8千人が亡くなった",
"当時、インド洋には津波警報の仕組みがほぼなく、情報が届かなかったことが被害を大きくした一因とされる",
"この災害をきっかけに、インド洋でも津波警報システムの整備が進められた",
"海水が引くなどの「津波の前兆」を知っていた人が助かった事例も報告されている",
],
"japan_angle": "警報システムの有無が生死を分けた事例。日本では警報を「受け取って行動する」ことが前提であり、津波の前兆現象の知識も教訓になる",
"title_hint": "スマトラ沖地震（2004年）警報がなかった海で何が起きたか、津波情報の大切さ",
"slug": "sumatra-earthquake-2004-lessons",
},
{
"id": "mexico-city-1985",
"name": "メキシコ地震（メキシコシティの被害）",
"year_label": "1985年",
"region": "メキシコ・ミチョアカン沖／メキシコシティ",
"magnitude": "M8.0",
"deaths": "約9,500人（推計には幅がある）",
"facts": [
"1985年9月19日、ミチョアカン沖で発生したM8.0の地震",
"震源から約350km離れたメキシコシティで、特に大きな被害が出た",
"メキシコシティはかつての湖の底に作られた街で、軟らかい地盤が長周期の揺れ（ゆっくり大きな揺れ）を増幅した",
"その揺れと共振しやすい中層のビルが多数倒壊した",
"遠くの地震でも、地盤の条件次第で大きな被害が出ることを示した",
],
"japan_angle": "東京の埋立地や大河川沿いの低地など、軟弱地盤の上に立つ高層建築物にも通じる話。長周期地震動への備えが教訓になる",
"title_hint": "メキシコシティ地震（1985年）震源から350km離れた首都が、なぜ大きく揺れたのか",
"slug": "mexico-city-earthquake-1985-lessons",
},
{
"id": "northridge-1994",
"name": "ノースリッジ地震",
"year_label": "1994年",
"region": "アメリカ・ロサンゼルス近郊",
"magnitude": "M6.7",
"deaths": "57人",
"facts": [
"1994年1月17日に発生したM6.7の地震",
"原因は、地表に現れていない伏在断層（ブラインドスラスト）の活動だった",
"高速道路の高架が崩落・損傷し、都市の交通網が大きな打撃を受けた",
"この地震の後、カリフォルニアでは橋や高架の耐震補強が本格的に進められた",
"マグニチュードが比較的小さくても、都市の真下で起きれば大きな被害になることを示した",
],
"japan_angle": "日本にも、まだ知られていない伏在断層が都市の地下に隠れている可能性があるとされる。高架道路や橋の耐震補強の重要性が教訓になる",
"title_hint": "ノースリッジ地震（1994年）M6.7でも高速道路が崩れた、伏在断層と都市直下の教訓",
"slug": "northridge-earthquake-1994-lessons",
},
{
"id": "izmit-1999",
"name": "イズミット地震",
"year_label": "1999年",
"region": "トルコ北西部（北アナトリア断層）",
"magnitude": "M7.6",
"deaths": "約1万7千人超",
"facts": [
"1999年8月17日に発生したM7.6の地震",
"北アナトリア断層が約100km以上にわたってずれ動き、断層の真上や周辺の都市が大きな被害を受けた",
"倒壊した建物の多くで、耐震性の不足が指摘された",
"この地震の後、トルコでは建物の耐震基準や検査の仕組みが見直された",
"北アナトリア断層では、20世紀に大地震の発生場所が西へ順に移ってきたことが知られている",
],
"japan_angle": "日本にも活断層の真上に街が広がる地域は多い。断層の位置を知り、建物の耐震性を確保することの大切さが教訓になる",
"title_hint": "イズミット地震（1999年）活断層の真上の街に何が起きたか、日本の断層沿いの教訓",
"slug": "izmit-earthquake-1999-lessons",
},
{
"id": "turkey-syria-2023",
"name": "トルコ・シリア地震",
"year_label": "2023年",
"region": "トルコ南東部・シリア北部",
"magnitude": "M7.8（その後M7.5の地震も発生）",
"deaths": "5万9千人超（トルコ・シリア合計）",
"facts": [
"2023年2月6日、トルコ南東部でM7.8の地震が発生し、同日にM7.5の地震も続いた",
"多くの建物が、階がつぶれるように崩れる「パンケーキ崩壊」を起こした",
"倒壊した建物の中には、鉄筋の不足など施工不良が指摘されたものも多かった",
"トルコには耐震基準自体は存在したが、守られていない建物が少なくなかったことが問題になった",
"真冬の寒さの中での救助・避難生活も大きな課題になった",
],
"japan_angle": "耐震基準は「ある」だけでは足りず、実際に守られて初めて意味を持つ。自分の家の耐震診断や、新築・購入時の確認が教訓になる",
"title_hint": "トルコ・シリア地震（2023年）基準があっても守られなければ、建物は人を守れない",
"slug": "turkey-syria-earthquake-2023-lessons",
},
{
"id": "istanbul-naf-risk",
"name": "イスタンブールと北アナトリア断層",
"year_label": "（リスク解説）",
"region": "トルコ・イスタンブール沖（マルマラ海）",
"magnitude": "M7級の可能性が研究者から指摘されている",
"deaths": "（過去の災害ではなく、今後のリスクを扱う記事）",
"facts": [
"北アナトリア断層では、1939年のエルズィンジャン地震以降、大地震の発生場所が東から西へ順に移ってきたとされる",
"1999年のイズミット地震で、破壊はイスタンブールに近いマルマラ海の近くまで進んだ",
"マルマラ海の区間では、1766年を最後に大きな地震が起きていないとされる",
"そのため研究者の間では、イスタンブール近郊でM7級の地震が起こる可能性が指摘され続けている",
"イスタンブールでは、建物の耐震補強や防災計画の見直しが進められている",
],
"japan_angle": "「大きな地震が長く起きていない場所ほど、ひずみがたまっている可能性がある」という考え方は、日本の活断層や南海トラフの評価でも使われる。静かな期間を「安全」と思わないことが教訓になる",
"title_hint": "イスタンブール沖に残された断層の空白域、研究者がM7級を警戒する理由",
"slug": "istanbul-north-anatolian-fault-risk",
},
{
"id": "cascadia-general",
"name": "カスケード沈み込み帯（総論）",
"year_label": "（まとめ解説）",
"region": "北アメリカ西海岸（カスケード沈み込み帯）",
"magnitude": "M9級が繰り返し発生してきたとされる",
"deaths": "（個別の災害ではなく、沈み込み帯全体のまとめ記事）",
"facts": [
"カスケード沈み込み帯は、北アメリカ西海岸に沿って約1,000km続くプレートの境界",
"海底の地層調査から、過去約1万年間にM9級の巨大地震が繰り返し起きてきたことがわかっている",
"発生の間隔は平均すると約300〜500年とされ、最後の発生は1700年",
"アメリカとカナダでは、津波避難施設の整備や建物の耐震化など、巨大地震への備えが進められている",
"日本と同じく、沖合の沈み込み帯で起きる地震と津波が最大のリスクとされる地域",
],
"japan_angle": "同じ沈み込み帯の巨大地震でも、国によって備えの進み方は違う。日本の南海トラフ対策と比べることで、自分の地域の備えを見直すきっかけになる",
"title_hint": "カスケード沈み込み帯とは、M9が繰り返されてきた北米の海溝と日本の共通点",
"slug": "cascadia-subduction-zone-guide",
},
{
"id": "himalaya-nepal-2015",
"name": "ネパール地震とヒマラヤの大地震",
"year_label": "2015年",
"region": "ネパール・ヒマラヤ山脈",
"magnitude": "M7.8",
"deaths": "約9,000人",
"facts": [
"2015年4月25日、ネパールのゴルカでM7.8の地震が発生し、約9,000人が亡くなった",
"ヒマラヤは、インドプレートがユーラシアプレートにぶつかり続けてできた山脈で、今も地面が押し合っている",
"1934年にはビハールでM8.0の地震が起きている",
"ヒマラヤの地下には、まだひずみがたまり続けている区間があると研究されている",
"レンガ造りの建物が多く、耐震化の遅れが被害を大きくした",
],
"japan_angle": "プレート同士がぶつかる場所では、山ができるほどの力が地面を押し続けている。日本列島も同じプレートの力の中にあり、地形の成り立ちと地震の関係を知ることが教訓になる",
"title_hint": "ネパール地震（2015年）とヒマラヤ、世界最高峰の足元でたまり続けるひずみ",
"slug": "nepal-himalaya-earthquake-lessons",
},
{
"id": "new-madrid-1811",
"name": "ニューマドリード地震",
"year_label": "1811〜1812年",
"region": "アメリカ中部（ミシシッピ川流域）",
"magnitude": "M7級が3回（最大は推定M7.5前後）",
"deaths": "当時の人口が少なく、死者数は限定的だったとされる",
"facts": [
"1811年12月から1812年2月にかけて、アメリカ中部でM7級の地震が3回発生した",
"ミシシッピ川が逆流したように見えたと伝えられ、地面の隆起と沈降でリールフット湖ができた",
"発生場所はプレートの境界ではなく、大陸の真ん中（プレート内部）だった",
"揺れは遠く東海岸の都市でも感じられたと記録されている",
"この地域では今も小さな地震が続いており、再び大きな地震が起きる可能性が研究されている",
],
"japan_angle": "大きな地震はプレートの境界だけで起きるわけではない。日本でも、活断層が知られていない場所で地震が起きることがあり、「ここは大丈夫」と言い切れる場所はないことが教訓になる",
"title_hint": "ニューマドリード地震（1811年）プレートの真ん中で起きた大地震と、川が逆流した夜",
"slug": "new-madrid-earthquake-1811-lessons",
},
]



# ===================================================
# メモリ管理（消費済みトピックの記録）
# ===================================================
def load_memory() -> dict:
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_memory(memory: dict):
    memory["last_updated"] = datetime.now(timezone(timedelta(hours=9))).strftime("%Y-%m-%d %H:%M JST")
    with open(MEMORY_FILE, "w", encoding="utf-8") as f:
        json.dump(memory, f, ensure_ascii=False, indent=2)


def select_next_topic(memory: dict) -> dict | None:
    """未使用のトピックを優先順（リスト順）に1つ返す。なければ None"""
    used = set(memory.get("lessons_used_topic_ids", []))
    for topic in LESSON_TOPICS:
        if topic["id"] not in used:
            return topic
    return None


# ===================================================
# 記事生成（Claude API）
# ===================================================
def generate_lesson_article(topic: dict) -> dict:
    facts_text = "\n".join([f"・{f}" for f in topic["facts"]])
    amazon_pick = random.sample(THEME_INFO["amazon_items"], min(3, len(THEME_INFO["amazon_items"])))
    amazon_examples = "\n".join([
        f'  例：<a href="https://www.amazon.co.jp/s?k={kw}&tag={AMAZON_TAG}" target="_blank" rel="noopener sponsored">{label}</a>'
        for label, kw in amazon_pick
    ])

    user_prompt = f"""
「海外地震の歴史・教訓」シリーズの記事を1本書いてください。
このシリーズは、過去の海外の大地震を題材に、日本の読者が備えに活かせる教訓を伝える読み物です。

【題材】
- 地震名：{topic['name']}
- 年代：{topic['year_label']}
- 地域：{topic['region']}
- 規模：{topic['magnitude']}
- 死者数：{topic['deaths']}

【公式記録ベースの事実（この範囲の事実・数値だけを使うこと）】
{facts_text}

【日本への教訓の切り口】
{topic['japan_angle']}

【タイトルのルール】
- タイトルに日付は絶対に入れない
- 形式：「地名または地震名（西暦）＋何が起きたか＋日本への教訓や読みたくなる要素」
- 参考例：「{topic['title_hint']}」

【記事の構成（この順番でH2見出しを作る）】
1. 導入：その地震の概要（いつ・どこ・規模・被害）を3行程度で
2. 何が起きたか：被害と特徴（地形・建物・津波など）を時系列や要素別に
3. なぜ起きたか：プレート・断層・地盤の仕組みをやさしく
4. その後の変化：耐震基準・防災制度・研究がどう変わったか（事実の範囲で。書けない場合は無理に作らず、その地域で知られている備えの取り組みに触れる）
5. 日本への教訓：上の「切り口」をもとに、日本のどの地域・条件と似ているか、自宅でできる備えに接続する
6. まとめ：関連する過去の教訓記事にも触れつつ締める

【正確性のルール（厳守）】
- 死者数・マグニチュード・年代などの数値は、上の「事実」に書かれたものだけを使う。それ以外の数値は書かない
- 諸説あるものは「約」「とされています」「と考えられています」と幅を持たせて書く
- 「日本でも同じことが必ず起きる」のような断定・煽りは禁止。「地形や条件が似ているため、研究対象になっている」程度の表現にとどめる
- 事実にないエピソードや人物の発言を創作しない

【その他の要件】
- 文字数：2,000〜3,000文字
- Amazonアフィリエイトリンクを2〜3個、備えの話題に自然に挿入する：
{amazon_examples}
- 記事末尾に【参照情報】として、出典（USGS＝アメリカ地質調査所などの公開記録をもとにした旨と https://earthquake.usgs.gov/ ）をHTMLリスト形式で記載
- 記事末尾に「※この記事はAIキャラ・ナナが、USGS等の公開記録をもとに自動生成しました。」を記載

【出力形式】
JSON形式のみで出力してください（マークダウン記法・コードブロックは不要）：
{{
  "title": "記事タイトル",
  "slug": "{topic['slug']}",
  "content": "記事本文（HTML形式、h2タグ使用、Markdown記法禁止）",
  "excerpt": "記事の概要（100文字程度）",
  "tags": ["タグ1", "タグ2", "タグ3"]
}}
"""

    response = requests.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "Content-Type":      "application/json",
            "x-api-key":         CLAUDE_API_KEY,
            "anthropic-version": "2023-06-01",
        },
        json={
            "model":   "claude-haiku-4-5-20251001",
            "max_tokens": 8000,
            "system":  ec.NANA_CHARACTER_PROMPT,
            "messages": [{"role": "user", "content": user_prompt}],
        },
        timeout=280,
    )
    response.raise_for_status()
    raw = response.json()["content"][0]["text"].strip()
    raw = raw.replace("```json", "").replace("```", "").strip()

    try:
        article = json.loads(raw)
    except json.JSONDecodeError:
        # パースに失敗した場合はエラー文言入りの記事を作り、
        # 投稿側のフェイルセーフで必ず止める（earthquake_content と同じ流儀）
        print("  → JSONパースエラー。フェイルセーフ対象の記事として処理します...")
        title_m   = re.search(r'"title"\s*:\s*"([^"]+)"', raw)
        excerpt_m = re.search(r'"excerpt"\s*:\s*"([^"]+)"', raw)
        article = {
            "title":   title_m.group(1) if title_m else topic["title_hint"],
            "slug":    topic["slug"],
            "content": "<p>※記事生成中にエラーが発生しました。</p>",
            "excerpt": excerpt_m.group(1) if excerpt_m else "",
            "tags":    [],
        }

    # スラッグはトピック側で固定する（重複・表記ゆれ防止）
    article["slug"] = topic["slug"]

    # Markdown太字をHTMLに変換
    content = article.get("content", "")
    content = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', content)

    # Amazonリンクの横に楽天リンクを自動追加
    content = ec.add_rakuten_links(content)

    # YouTubeセクションを記事末尾（参照情報の直前）に挿入
    youtube_html = ec.build_youtube_section(THEME_INFO["id"])
    if youtube_html:
        if "【参照情報】" in content:
            content = content.replace("【参照情報】", youtube_html + "\n<h2>【参照情報】</h2>\n", 1)
        elif "参照情報" in content:
            content = content.replace("参照情報", youtube_html + "\n<h2>参照情報</h2>\n", 1)
        else:
            content += "\n" + youtube_html

    article["content"] = content
    return article


# ===================================================
# メイン処理
# ===================================================
def run_once():
    # ⏸️ 一時停止（2026-12-17）：ConoHa障害でWordPressへ投稿できない間、
    # Claudeクレジットを消費しないよう生成前に終了する。復旧後にこの4行を削除して再開。
    print("⏸️ 一時停止中（ConoHa障害対応）：生成せず終了します")
    return
    jst_now = datetime.now(timezone(timedelta(hours=9)))
    print(f"[{jst_now.strftime('%Y-%m-%d %H:%M JST')}] 海外の教訓記事 生成開始")

    if not CLAUDE_API_KEY:
        print("❌ CLAUDE_API_KEY が設定されていません")
        return

    memory = load_memory()

    # 次のトピックを選択（優先順・未使用のもの）
    topic = select_next_topic(memory)
    if topic is None:
        print("📚 教訓トピック12本はすべて使用済みです。第2弾のネタ追加待ちのため、今回は記事を生成しません。")
        return
    print(f"  → 今回のトピック: {topic['name']}（{topic['year_label']}）")

    # 記事生成
    print("✍️  AIナナで記事生成中...")
    article = generate_lesson_article(topic)
    print(f"  → タイトル: {article['title']}")

    # WordPress投稿（earthquake_content の投稿処理＝フェイルセーフ付き）
    print("📝 WordPress投稿中...")
    result = ec.post_to_wordpress(article, THEME_INFO)

    if result:
        print(f"  → 投稿成功！ ID:{result['id']} / {result.get('link','')}")
        memory.setdefault("lessons_used_topic_ids", []).append(topic["id"])
        memory.setdefault("lessons_published_titles", []).append(article["title"])
        save_memory(memory)
        print("  → メモリ更新完了")
    else:
        print("  → 投稿失敗（トピックは未消費のまま次回リトライします）")


def main():
    run_once()


if __name__ == "__main__":
    main()
