# 🚴 競輪予想LINE Bot - 鉄板の守

Google Gemini APIを活用した競輪予想を自動で行い、LINEで通知するBotです。  
仮想通貨（10,000円）を用いた収支シミュレーション機能付き。

## 🎯 特徴

- **AI予想エンジン「鉄板の守」**: 的中率重視の堅実な予想ロジック
- **悪魔の証明**: 本命が飛ぶシナリオを事前にシミュレーション
- **簡易ケリー基準**: 自信度に応じた資金配分で破産リスクを軽減
- **完全自動化**: GitHub Actionsで朝の予想配信、夜の結果報告を自動実行
- **コストゼロ運用**: 無料枠のGemini API + GitHub Actions

## 📁 プロジェクト構成

```
keirin-bot/
├── .github/
│   └── workflows/
│       ├── morning.yml      # 朝のジョブ（予想配信）
│       └── night.yml        # 夜のジョブ（結果報告）
├── src/
│   ├── __init__.py
│   ├── scraper.py           # 楽天Kドリームス スクレイパー
│   ├── ai_engine.py         # Gemini予想エンジン
│   ├── trader.py            # 資金管理（ケリー基準）
│   └── bot.py               # メイン制御 & LINE通知
├── data/
│   └── data.json            # 収支・学習データ
├── requirements.txt
└── README.md
```

## 🚀 セットアップ

### 1. リポジトリをFork/Clone

```bash
git clone https://github.com/your-username/keirin-bot.git
cd keirin-bot
```

### 2. 依存関係のインストール（ローカル開発用）

```bash
pip install -r requirements.txt
```

### 3. 環境変数の設定

#### GitHub Secrets に以下を登録:

| Secret Name | 説明 |
|-------------|------|
| `GEMINI_API_KEY` | [Google AI Studio](https://makersuite.google.com/app/apikey) で取得 |
| `LINE_CHANNEL_ACCESS_TOKEN` | [LINE Developers](https://developers.line.biz/) で取得 |
| `LINE_USER_ID` | LINE公式アカウントの管理画面で確認 |

#### ローカル実行時は `.env` ファイルを作成:

```env
GEMINI_API_KEY=your_gemini_api_key
LINE_CHANNEL_ACCESS_TOKEN=your_line_token
LINE_USER_ID=your_line_user_id
```

## 💻 使い方

### ローカルでのテスト実行

```bash
cd src

# デモ実行（APIキー不要）
python bot.py demo

# 朝のジョブ（デモモード）
python bot.py morning --demo

# 夜のジョブ（デモモード）
python bot.py night --demo

# 収支レポートのみ表示
python bot.py report
```

### GitHub Actions での自動実行

リポジトリにpushすると、以下のスケジュールで自動実行されます：

- **朝のジョブ**: 毎日 JST 9:00
- **夜のジョブ**: 毎日 JST 21:00

手動実行も可能です（Actions タブから workflow_dispatch）

## 🧠 AI予想ロジック「鉄板の守」

### コンセプト

> 「10回の的中より、1回のトリガミ・ハズレを憎む」

### 分析アルゴリズム

1. **バンク特性補正**
   - 33バンク: 先行有利（+20%評価）
   - 400バンク: バランス型
   - 500バンク: 追込有利

2. **ライン結束力分析**
   - コメントから結束度をセンチメント分析
   - 「信頼」「任せる」→ プラス評価
   - 「自力」「単騎」→ マイナス評価

3. **悪魔の証明（The Devil's Proof）**
   - 本命が負けるシナリオを3つ作成
   - リスク確率が10%超で「見送り（KEN）」判定

### 出力例

```json
{
  "decision": "GO",
  "confidence_score": 0.82,
  "bet_recommendation": {
    "type": "3rentan",
    "buy": ["1-2-4", "1-2-7"]
  },
  "devils_proof": {
    "scenarios": ["ブロックで位置取り失敗", "ハイペースでスタミナ切れ"],
    "risk_probability": 0.08
  }
}
```

## 💰 資金管理（簡易ケリー基準）

### 計算式

```
ベット額 = 現在資金 × (自信度 × 0.1)
```

### 制約

- 最大ベット: 資金の10%まで
- 最小ベット: 100円
- 100円単位に丸め

### 例

| 資金 | 自信度 | ベット額 |
|------|--------|----------|
| 10,000円 | 80% | 800円 |
| 8,000円 | 90% | 700円 |
| 5,000円 | 70% | 300円 |

## 📊 収支レポート例

```
📊 【競輪Bot 収支レポート】

💰 現在の資金: ¥12,400
   初期資金:   ¥10,000
   損益:       +¥2,400

📈 統計情報:
   総ベット数: 15回
   的中:       5回
   不的中:     8回
   見送り:     12回
   勝率:       38.5%

💵 投資効率:
   総投資額:   ¥8,500
   総払戻額:   ¥10,900
   回収率:     128.2%
```

## ⚠️ 免責事項

- このBotは**シミュレーション目的**です
- 実際の金銭を賭けることは推奨しません
- 競輪は公営ギャンブルであり、法律を遵守してください
- スクレイピングは楽天Kドリームスの利用規約に従ってください

## 📝 ライセンス

MIT License

## 🤝 コントリビューション

Issue や Pull Request は歓迎します！

---

**開発者**: Claude (Anthropic AI Assistant)  
**バージョン**: 1.0.0
