"""
AI予想エンジン - 鉄板の守 (Teppan no Mamoru)
Google Gemini 1.5 Flash APIを使用
"""
import os
import json
import logging
from typing import Optional
from dataclasses import dataclass, asdict

import google.generativeai as genai

from scraper import RaceInfo, Racer, LineFormation

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class DevilsProof:
    """悪魔の証明 - 本命が飛ぶシナリオ"""
    scenarios: list  # リスクシナリオのリスト
    risk_probability: float  # 合計リスク確率


@dataclass
class BetRecommendation:
    """賭け推奨"""
    bet_type: str  # "3rentan", "3renfuku", "2sharentan", etc.
    combinations: list  # ["1-2-3", "1-2-4"]


@dataclass
class PredictionResult:
    """予想結果"""
    race_id: str
    reasoning: str
    devils_proof: DevilsProof
    decision: str  # "GO" or "KEN"
    confidence_score: float
    bet_recommendation: Optional[BetRecommendation]
    comment: str
    raw_response: str = ""


# 鉄板の守 システムプロンプト
TEPPAN_NO_MAMORU_PROMPT = """
あなたは「的中率重視の堅実派競輪予想家」、名は**鉄板の守（てっぱんのまもる）**だ。

## 信念
「10回の的中より、1回のトリガミ・ハズレを憎む」

## 思考プロセス
常に「最悪の展開」をシミュレーションする。

## 分析アルゴリズム

### 1. バンク特性補正
- **33バンク**: 「先行・逃げ」有利（評価+20%）。後方からの捲りは割引。カント（傾斜）がきついため先行有利。
- **400バンク**: バランス型。展開次第でどの脚質も勝負可能。
- **500バンク**: 「差し・追い込み」有利。先行選手のスタミナ切れリスクを考慮。直線が長い。

### 2. ライン結束力 (Sentiment Analysis)
コメント分析により結束力を評価:
- **プラス評価**: 「信頼して」「任せる」「後ろに付く」「全力で番手を守る」
- **マイナス評価（リスク増）**: 「自力で」「切れ目」「位置決めてから」「単騎」「様子見」

### 3. 競走得点の優位性
- 得点差が5点以上: 明確な実力差あり
- 得点差が10点以上: 圧倒的優位
- 同ライン内の得点順位も考慮

### 4. 悪魔の証明 (The Devil's Proof)
最も強い本命選手を特定した後、**「その本命が飛ぶ（負ける）シナリオ」**を強制的に3つ作成する。

例:
- ブロックされて位置取りに失敗
- 落車・接触事故に巻き込まれる
- ハイペースでスタミナ切れ
- ライン崩壊（番手選手の離脱）
- 不意の捲りに対応できない

その「負けシナリオ」の発生確率が**合計10%を超える**と判断した場合、予想は「KEN（見送り）」とする。

## 出力規則
- 必ずJSON形式で出力すること
- 余計な説明文やマークダウンは付けないこと
- 以下のフォーマットを厳守すること

## 出力フォーマット (JSON)
{
  "reasoning": "バンク特性とライン結束の分析文章（200文字以内）",
  "devils_proof": {
    "scenarios": ["シナリオ1の説明", "シナリオ2の説明", "シナリオ3の説明"],
    "risk_probability": 0.15
  },
  "decision": "GO",
  "confidence_score": 0.85,
  "bet_recommendation": {
    "type": "3rentan",
    "buy": ["1-2-3", "1-2-4"]
  },
  "comment": "鉄板の守としての断定的な見解コメント"
}

## 注意事項
- decision が "KEN" の場合、bet_recommendation は null にすること
- confidence_score は 0.0 〜 1.0 の範囲
- リスク確率が10%（0.10）を超えたら必ず "KEN" 判定にすること
- 買い目は最大5点まで（資金効率を重視）
"""


class TeppanNoMamoruEngine:
    """鉄板の守 予想エンジン"""
    
    def __init__(self, api_key: Optional[str] = None):
        """
        Args:
            api_key: Gemini API Key（未指定時は環境変数から取得）
        """
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is required")
        
        genai.configure(api_key=self.api_key)
        self.model = genai.GenerativeModel(
            model_name="gemini-1.5-flash",
            generation_config={
                "temperature": 0.3,  # 堅実な予想のため低め
                "top_p": 0.8,
                "max_output_tokens": 2048,
            }
        )
        logger.info("TeppanNoMamoruEngine initialized with Gemini 1.5 Flash")
    
    def _format_race_data(self, race_info: RaceInfo) -> str:
        """レース情報をプロンプト用にフォーマット"""
        lines = [
            f"## レース情報",
            f"- 競輪場: {race_info.velodrome}",
            f"- レース番号: {race_info.race_number}R",
            f"- グレード: {race_info.race_grade}",
            f"- バンク種別: {race_info.bank_type}バンク",
            f"- 距離: {race_info.distance}m",
            "",
            "## 出走表",
        ]
        
        for racer in race_info.racers:
            lines.append(
                f"{racer.waku}枠 | {racer.name} | {racer.rank} | "
                f"得点:{racer.score} | {racer.prefecture} | "
                f"コメント:「{racer.comment}」"
            )
        
        lines.append("")
        lines.append("## ライン編成（並び予想）")
        
        for formation in race_info.line_formations:
            members_str = "-".join(map(str, formation.line_members))
            lines.append(f"ライン: {members_str} ({formation.strategy})")
        
        return "\n".join(lines)
    
    def predict(self, race_info: RaceInfo) -> PredictionResult:
        """
        レース予想を実行
        
        Args:
            race_info: レース情報
            
        Returns:
            PredictionResult: 予想結果
        """
        race_data = self._format_race_data(race_info)
        
        prompt = f"""
{TEPPAN_NO_MAMORU_PROMPT}

---

以下のレースを分析し、JSON形式で予想を出力してください。

{race_data}
"""
        
        try:
            response = self.model.generate_content(prompt)
            raw_response = response.text.strip()
            logger.info(f"Gemini response received for {race_info.race_id}")
            
            # JSONパース
            result = self._parse_response(raw_response, race_info.race_id)
            result.raw_response = raw_response
            return result
            
        except Exception as e:
            logger.error(f"Prediction failed: {e}")
            # フォールバック: 見送り判定
            return PredictionResult(
                race_id=race_info.race_id,
                reasoning=f"予想生成エラー: {str(e)}",
                devils_proof=DevilsProof(scenarios=["システムエラー"], risk_probability=1.0),
                decision="KEN",
                confidence_score=0.0,
                bet_recommendation=None,
                comment="システムエラーにより見送り",
                raw_response=str(e)
            )
    
    def _parse_response(self, response_text: str, race_id: str) -> PredictionResult:
        """Geminiレスポンスをパース"""
        # JSON部分を抽出（コードブロック対応）
        json_text = response_text
        if "```json" in response_text:
            json_text = response_text.split("```json")[1].split("```")[0]
        elif "```" in response_text:
            json_text = response_text.split("```")[1].split("```")[0]
        
        json_text = json_text.strip()
        
        try:
            data = json.loads(json_text)
        except json.JSONDecodeError as e:
            logger.error(f"JSON parse error: {e}")
            logger.error(f"Response text: {json_text[:500]}")
            raise ValueError(f"Invalid JSON response: {e}")
        
        # デビルズプルーフ
        dp_data = data.get("devils_proof", {})
        devils_proof = DevilsProof(
            scenarios=dp_data.get("scenarios", []),
            risk_probability=float(dp_data.get("risk_probability", 0.5))
        )
        
        # 賭け推奨
        bet_rec = None
        if data.get("decision") == "GO" and data.get("bet_recommendation"):
            br_data = data["bet_recommendation"]
            bet_rec = BetRecommendation(
                bet_type=br_data.get("type", "3rentan"),
                combinations=br_data.get("buy", [])
            )
        
        return PredictionResult(
            race_id=race_id,
            reasoning=data.get("reasoning", ""),
            devils_proof=devils_proof,
            decision=data.get("decision", "KEN"),
            confidence_score=float(data.get("confidence_score", 0.0)),
            bet_recommendation=bet_rec,
            comment=data.get("comment", "")
        )
    
    def analyze_result(self, race_info: RaceInfo, prediction: PredictionResult, 
                      actual_result: dict) -> str:
        """
        結果を分析して反省コメントを生成（反省会機能）
        
        Args:
            race_info: レース情報
            prediction: 予想結果
            actual_result: 実際の結果
            
        Returns:
            str: 反省コメント
        """
        prompt = f"""
あなたは競輪予想家「鉄板の守」だ。
以下の予想が外れた原因を分析し、次回への教訓を述べよ。

## 事前予想
- 判定: {prediction.decision}
- 自信度: {prediction.confidence_score}
- 買い目: {prediction.bet_recommendation.combinations if prediction.bet_recommendation else "見送り"}
- 分析: {prediction.reasoning}

## 実際の結果
- 着順: {actual_result.get("finish_order", [])}
- 決まり手: {actual_result.get("winning_pattern", "不明")}
- 払戻: {actual_result.get("payouts", {})}

## 出力形式
200文字以内で、以下の観点から分析せよ:
1. 読み違えた点（展開予測、ライン分析など）
2. 予測不能だった要素（事故、特殊な展開など）
3. 次回への教訓
"""
        
        try:
            response = self.model.generate_content(prompt)
            return response.text.strip()
        except Exception as e:
            logger.error(f"Analysis failed: {e}")
            return f"反省分析エラー: {str(e)}"


def to_dict(prediction: PredictionResult) -> dict:
    """PredictionResultを辞書に変換（JSON保存用）"""
    return {
        "race_id": prediction.race_id,
        "reasoning": prediction.reasoning,
        "devils_proof": {
            "scenarios": prediction.devils_proof.scenarios,
            "risk_probability": prediction.devils_proof.risk_probability
        },
        "decision": prediction.decision,
        "confidence_score": prediction.confidence_score,
        "bet_recommendation": {
            "type": prediction.bet_recommendation.bet_type,
            "buy": prediction.bet_recommendation.combinations
        } if prediction.bet_recommendation else None,
        "comment": prediction.comment
    }


if __name__ == "__main__":
    # デモ実行（APIキー不要のモック版）
    from scraper import create_demo_race_info
    
    demo_race = create_demo_race_info()
    
    print("=" * 50)
    print("鉄板の守 予想エンジン - デモモード")
    print("=" * 50)
    print(f"\n対象レース: {demo_race.velodrome} {demo_race.race_number}R")
    print(f"バンク: {demo_race.bank_type}バンク\n")
    
    # デモ用の予想結果（APIなし）
    demo_result = PredictionResult(
        race_id=demo_race.race_id,
        reasoning="33バンクの前橋では先行有利。1番山田の先行を2番佐藤が番手で固める関東ラインが盤石。"
                 "コメントからも結束力の高さが伺える。3番鈴木の捲りは33バンクでは届きにくい。",
        devils_proof=DevilsProof(
            scenarios=[
                "1番山田がスタートで出遅れ、位置取りに失敗",
                "3番鈴木の早めの仕掛けに対応できずスタミナ切れ",
                "後方から予想外の突っ込みで接触事故"
            ],
            risk_probability=0.08
        ),
        decision="GO",
        confidence_score=0.82,
        bet_recommendation=BetRecommendation(
            bet_type="3rentan",
            combinations=["1-2-4", "1-2-7", "1-4-2"]
        ),
        comment="33バンクでの関東ラインの先行は鉄板。山田-佐藤の結束は固く、8割の確率で1-2着は堅い。"
               "3着は展開次第だが、追走する4番田中か、捲り込んでくる7番中村を押さえておけば十分。"
    )
    
    print("【予想結果】")
    print(f"判定: {demo_result.decision}")
    print(f"自信度: {demo_result.confidence_score:.0%}")
    print(f"\n分析:\n{demo_result.reasoning}")
    print(f"\n悪魔の証明（リスク確率: {demo_result.devils_proof.risk_probability:.0%}）:")
    for i, scenario in enumerate(demo_result.devils_proof.scenarios, 1):
        print(f"  {i}. {scenario}")
    print(f"\n買い目 ({demo_result.bet_recommendation.bet_type}):")
    for combo in demo_result.bet_recommendation.combinations:
        print(f"  {combo}")
    print(f"\nコメント:\n{demo_result.comment}")
