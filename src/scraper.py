"""
競輪データスクレイパー - 楽天Kドリームス対応
"""
import time
import logging
from datetime import datetime
from typing import Optional
from dataclasses import dataclass, field

import requests
from bs4 import BeautifulSoup
from tenacity import retry, stop_after_attempt, wait_exponential

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class Racer:
    """選手情報"""
    waku: int  # 枠番
    name: str
    age: int
    prefecture: str
    rank: str  # 級班 (S1, S2, A1, A2, A3)
    score: float  # 競走得点
    gear_ratio: str  # ギア倍率
    comment: str = ""
    recent_results: list = field(default_factory=list)


@dataclass
class LineFormation:
    """ライン編成"""
    line_members: list  # 枠番のリスト
    strategy: str  # 作戦（先行、追込など）
    comment: str = ""


@dataclass
class RaceInfo:
    """レース情報"""
    race_id: str
    velodrome: str  # 競輪場名
    velodrome_code: str
    race_number: int
    race_grade: str  # グレード (GP, GI, GII, GIII, FI, FII)
    race_type: str  # レース種別
    distance: int  # 距離
    bank_type: str  # バンク種別 (33, 400, 500)
    racers: list  # List[Racer]
    line_formations: list  # List[LineFormation]
    race_datetime: datetime
    deadline: datetime


class KeirinScraper:
    """楽天Kドリームス スクレイパー"""
    
    BASE_URL = "https://keirin.kdreams.jp"
    
    # 競輪場コード一覧
    VELODROME_CODES = {
        "函館": "01", "青森": "02", "いわき平": "03", "弥彦": "04",
        "前橋": "05", "取手": "06", "宇都宮": "07", "大宮": "08",
        "西武園": "09", "京王閣": "10", "立川": "11", "松戸": "12",
        "千葉": "13", "川崎": "14", "平塚": "15", "小田原": "16",
        "伊東": "17", "静岡": "18", "名古屋": "19", "岐阜": "20",
        "大垣": "21", "豊橋": "22", "富山": "23", "松阪": "24",
        "四日市": "25", "福井": "26", "奈良": "27", "向日町": "28",
        "和歌山": "29", "岸和田": "30", "玉野": "31", "広島": "32",
        "防府": "33", "高松": "34", "小松島": "35", "高知": "36",
        "松山": "37", "小倉": "38", "久留米": "39", "武雄": "40",
        "佐世保": "41", "別府": "42", "熊本": "43"
    }
    
    # バンク種別
    BANK_TYPES = {
        "33": ["前橋", "小倉"],
        "500": ["宇都宮", "大宮", "京王閣"],
        # 他は400バンク
    }
    
    def __init__(self, timeout: int = 30):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        })
        self.timeout = timeout
    
    def _get_bank_type(self, velodrome: str) -> str:
        """競輪場からバンク種別を取得"""
        for bank_type, velodromes in self.BANK_TYPES.items():
            if velodrome in velodromes:
                return bank_type
        return "400"
    
    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=2, max=10))
    def _fetch_page(self, url: str) -> BeautifulSoup:
        """ページ取得（リトライ付き）"""
        logger.info(f"Fetching: {url}")
        time.sleep(1.5)  # サーバー負荷軽減
        
        response = self.session.get(url, timeout=self.timeout)
        response.raise_for_status()
        response.encoding = response.apparent_encoding
        
        return BeautifulSoup(response.text, "lxml")
    
    def get_race_schedule(self, date: Optional[datetime] = None) -> list:
        """
        指定日のレース一覧を取得
        
        Returns:
            list: レース情報の辞書リスト
        """
        if date is None:
            date = datetime.now()
        
        date_str = date.strftime("%Y%m%d")
        url = f"{self.BASE_URL}/race/schedule/{date_str}/"
        
        try:
            soup = self._fetch_page(url)
            races = []
            
            # レース一覧テーブルを解析
            race_tables = soup.select(".race-schedule-table, .raceCard")
            
            for table in race_tables:
                # 競輪場名を取得
                velodrome_elem = table.select_one(".velodrome-name, .stadium-name")
                if not velodrome_elem:
                    continue
                    
                velodrome = velodrome_elem.get_text(strip=True)
                
                # 各レースリンクを取得
                race_links = table.select("a[href*='/race/']")
                for link in race_links:
                    href = link.get("href", "")
                    if "/race/" in href:
                        races.append({
                            "velodrome": velodrome,
                            "url": self.BASE_URL + href if href.startswith("/") else href,
                            "date": date_str
                        })
            
            logger.info(f"Found {len(races)} races for {date_str}")
            return races
            
        except Exception as e:
            logger.error(f"Failed to get race schedule: {e}")
            return []
    
    def get_race_detail(self, race_url: str) -> Optional[RaceInfo]:
        """
        レース詳細情報を取得
        
        Args:
            race_url: レースページURL
            
        Returns:
            RaceInfo: レース情報（取得失敗時はNone）
        """
        try:
            soup = self._fetch_page(race_url)
            
            # レース基本情報の取得
            race_header = soup.select_one(".race-header, .raceHeader")
            if not race_header:
                logger.warning(f"Race header not found: {race_url}")
                return None
            
            # 競輪場名
            velodrome_elem = race_header.select_one(".velodrome, .stadium")
            velodrome = velodrome_elem.get_text(strip=True) if velodrome_elem else "不明"
            
            # レース番号
            race_num_elem = race_header.select_one(".race-number, .raceNo")
            race_number = 1
            if race_num_elem:
                race_text = race_num_elem.get_text(strip=True)
                import re
                match = re.search(r"(\d+)", race_text)
                if match:
                    race_number = int(match.group(1))
            
            # 出走表（選手情報）の取得
            racers = self._parse_racers(soup)
            
            # ライン編成の取得
            line_formations = self._parse_line_formations(soup)
            
            # RaceInfoの作成
            race_info = RaceInfo(
                race_id=f"{velodrome}_{race_number}",
                velodrome=velodrome,
                velodrome_code=self.VELODROME_CODES.get(velodrome, "00"),
                race_number=race_number,
                race_grade="FI",  # デフォルト値
                race_type="予選",
                distance=2000,  # デフォルト値
                bank_type=self._get_bank_type(velodrome),
                racers=racers,
                line_formations=line_formations,
                race_datetime=datetime.now(),
                deadline=datetime.now()
            )
            
            return race_info
            
        except Exception as e:
            logger.error(f"Failed to get race detail: {e}")
            return None
    
    def _parse_racers(self, soup: BeautifulSoup) -> list:
        """出走表から選手情報を解析"""
        racers = []
        
        # 出走表テーブルを探す
        racer_table = soup.select_one(".shutsuhyo, .race-table, .playerTable")
        if not racer_table:
            logger.warning("Racer table not found")
            return racers
        
        # 各行を解析
        rows = racer_table.select("tr.racer-row, tbody tr")
        
        for idx, row in enumerate(rows, start=1):
            try:
                cells = row.select("td")
                if len(cells) < 5:
                    continue
                
                # 枠番
                waku_elem = row.select_one(".waku, .frame-number")
                waku = int(waku_elem.get_text(strip=True)) if waku_elem else idx
                
                # 選手名
                name_elem = row.select_one(".racer-name, .player-name, a")
                name = name_elem.get_text(strip=True) if name_elem else "不明"
                
                # 年齢
                age_elem = row.select_one(".age")
                age = 30  # デフォルト値
                if age_elem:
                    import re
                    match = re.search(r"(\d+)", age_elem.get_text())
                    if match:
                        age = int(match.group(1))
                
                # 府県
                pref_elem = row.select_one(".prefecture, .pref")
                prefecture = pref_elem.get_text(strip=True) if pref_elem else "不明"
                
                # 級班
                rank_elem = row.select_one(".rank, .class")
                rank = rank_elem.get_text(strip=True) if rank_elem else "A3"
                
                # 競走得点
                score_elem = row.select_one(".score, .point")
                score = 0.0
                if score_elem:
                    try:
                        score = float(score_elem.get_text(strip=True))
                    except ValueError:
                        pass
                
                # ギア倍率
                gear_elem = row.select_one(".gear")
                gear_ratio = gear_elem.get_text(strip=True) if gear_elem else "3.92"
                
                # コメント
                comment_elem = row.select_one(".comment, .player-comment")
                comment = comment_elem.get_text(strip=True) if comment_elem else ""
                
                racer = Racer(
                    waku=waku,
                    name=name,
                    age=age,
                    prefecture=prefecture,
                    rank=rank,
                    score=score,
                    gear_ratio=gear_ratio,
                    comment=comment
                )
                racers.append(racer)
                
            except Exception as e:
                logger.warning(f"Failed to parse racer row: {e}")
                continue
        
        return racers
    
    def _parse_line_formations(self, soup: BeautifulSoup) -> list:
        """ライン編成（並び予想）を解析"""
        formations = []
        
        # ライン情報テーブルを探す
        line_section = soup.select_one(".line-info, .narabi, .formation")
        if not line_section:
            logger.warning("Line formation section not found")
            return formations
        
        # 各ラインを解析
        line_items = line_section.select(".line-item, .line-group, li")
        
        for item in line_items:
            try:
                # メンバーの枠番を取得
                member_elems = item.select(".member, .waku-number, span")
                members = []
                for elem in member_elems:
                    text = elem.get_text(strip=True)
                    import re
                    match = re.search(r"(\d)", text)
                    if match:
                        members.append(int(match.group(1)))
                
                if not members:
                    continue
                
                # 作戦（先行、追込など）
                strategy_elem = item.select_one(".strategy, .tactics")
                strategy = strategy_elem.get_text(strip=True) if strategy_elem else "自在"
                
                formation = LineFormation(
                    line_members=members,
                    strategy=strategy
                )
                formations.append(formation)
                
            except Exception as e:
                logger.warning(f"Failed to parse line formation: {e}")
                continue
        
        return formations
    
    def get_race_result(self, race_url: str) -> Optional[dict]:
        """
        レース結果を取得
        
        Returns:
            dict: 結果情報（着順、払戻金など）
        """
        # 結果ページURLに変換
        result_url = race_url.replace("/race/", "/result/")
        
        try:
            soup = self._fetch_page(result_url)
            
            result = {
                "finish_order": [],  # 着順（枠番リスト）
                "winning_pattern": "",  # 決まり手
                "payouts": {}  # 払戻金
            }
            
            # 着順を取得
            order_table = soup.select_one(".result-table, .finish-order")
            if order_table:
                order_rows = order_table.select("tr")
                for row in order_rows:
                    waku_elem = row.select_one(".waku, .frame")
                    if waku_elem:
                        import re
                        match = re.search(r"(\d)", waku_elem.get_text())
                        if match:
                            result["finish_order"].append(int(match.group(1)))
            
            # 決まり手を取得
            pattern_elem = soup.select_one(".winning-pattern, .kimarite")
            if pattern_elem:
                result["winning_pattern"] = pattern_elem.get_text(strip=True)
            
            # 払戻金を取得
            payout_table = soup.select_one(".payout-table, .haraimodoshi")
            if payout_table:
                payout_rows = payout_table.select("tr")
                for row in payout_rows:
                    bet_type_elem = row.select_one(".bet-type, th")
                    amount_elem = row.select_one(".amount, .payout, td")
                    
                    if bet_type_elem and amount_elem:
                        bet_type = bet_type_elem.get_text(strip=True)
                        import re
                        amount_text = amount_elem.get_text(strip=True)
                        match = re.search(r"([\d,]+)", amount_text)
                        if match:
                            amount = int(match.group(1).replace(",", ""))
                            result["payouts"][bet_type] = amount
            
            return result
            
        except Exception as e:
            logger.error(f"Failed to get race result: {e}")
            return None


# デモ用のダミーデータ生成
def create_demo_race_info() -> RaceInfo:
    """デモ用のレースデータを作成"""
    racers = [
        Racer(1, "山田太郎", 32, "埼玉", "S1", 117.5, "3.92", "今日は先行一本。信頼して付いてきてほしい"),
        Racer(2, "佐藤次郎", 28, "埼玉", "S1", 115.2, "3.92", "山田さんの番手から"),
        Racer(3, "鈴木三郎", 35, "群馬", "S2", 112.3, "3.93", "自力で勝負する"),
        Racer(4, "田中四郎", 30, "東京", "A1", 108.7, "3.92", "位置取りを大事にしたい"),
        Racer(5, "伊藤五郎", 26, "神奈川", "A1", 110.1, "3.92", "脚を溜めて直線勝負"),
        Racer(6, "渡辺六郎", 33, "静岡", "A2", 105.4, "3.93", "捲り一発狙い"),
        Racer(7, "中村七郎", 29, "愛知", "S2", 113.8, "3.92", "鈴木さんに付いていく"),
        Racer(8, "小林八郎", 31, "大阪", "A1", 107.2, "3.92", "展開次第で動く"),
        Racer(9, "山本九郎", 27, "福岡", "A2", 104.9, "3.93", "後方待機で差し狙い"),
    ]
    
    line_formations = [
        LineFormation([1, 2, 4], "先行", "関東ライン"),
        LineFormation([3, 7], "捲り", "北関東ライン"),
        LineFormation([5, 8], "追込", "南関東ライン"),
        LineFormation([6, 9], "捲り", "混成ライン"),
    ]
    
    return RaceInfo(
        race_id="maebashi_11",
        velodrome="前橋",
        velodrome_code="05",
        race_number=11,
        race_grade="GI",
        race_type="決勝",
        distance=2025,
        bank_type="33",
        racers=racers,
        line_formations=line_formations,
        race_datetime=datetime.now(),
        deadline=datetime.now()
    )


if __name__ == "__main__":
    # テスト実行
    scraper = KeirinScraper()
    
    # デモデータを表示
    demo_race = create_demo_race_info()
    print(f"Race: {demo_race.velodrome} {demo_race.race_number}R")
    print(f"Bank: {demo_race.bank_type}バンク")
    print("\n--- 出走表 ---")
    for racer in demo_race.racers:
        print(f"{racer.waku}枠 {racer.name} ({racer.rank}) 得点:{racer.score} 「{racer.comment}」")
    print("\n--- ライン編成 ---")
    for line in demo_race.line_formations:
        print(f"{line.line_members} - {line.strategy}")
