# めしガチャ

現在地や条件から飲食店をガチャ（スロット）で3店抽選して提示する、卒業制作のWebサービスです。本番サイトは **https://meshi.me** です。

## 使い方

1. 場所（現在地または駅名・地名）、予算、腹具合、ジャンル、検索範囲を選びます。
2. 「めしガチャを回す」を押すと、条件に合う実在店舗の候補を検索します。
3. レバーを引くとスロットのリールが回り、3店が抽選されます。気に入らなければ再抽選できます。
4. リールを選ぶと店舗詳細が開きます。「ここに決めた」でGoogleマップの経路案内を開き、決定履歴に記録します。

ログインやアカウントはありません。決定履歴はCookieで発行するランダムなIDに紐づけて保存します。

## 構成（本番）

```
ブラウザ
  └─ Route 53 (meshi.me)
       └─ CloudFront
            ├─ 静的ファイル → S3 (sotsugyo-seisaku)
            └─ /api/* → EC2 (t3.small, FastAPI, uvicorn, TCP 8000)
                         └─ ホットペッパーグルメAPI（店舗検索）
                         └─ SQLite (backend/meshi_gacha.db：決定履歴・検索ログ)
```

- フロントはVue 3（CDN読み込み、ビルド不要）で、`meshi-gacha/` にあります。
- APIサーバーはEC2上のFastAPI（Python）で、nginx・ALB・Auto Scaling・RDSは使いません。データベースはEC2上のSQLiteで実装します。
- 地名・駅名の検索はサーバー側でジオコーディングします（Nominatimを優先し、応答しなければPhotonにフォールバック。日本国内の結果だけを採用します）。
- セキュリティヘッダーはCloudFrontで付与しています。WAFはCloudFrontに関連付けていません。

## リポジトリ構成

```
.
├── .github/workflows/
│   ├── ci.yml                  # push / PR 時のテスト
│   ├── deploy.yml              # 本番デプロイ（S3同期 + CloudFront無効化 + EC2更新）
│   └── deploy-meshi-gacha.yml  # GitHub Pages へのデプロイ（旧公開用）
├── meshi-gacha/                # フロントエンド（Vue 3、静的ファイル）
│   ├── index.html
│   ├── app.js                  # 画面操作・検索・抽選
│   ├── styles.css
│   ├── cabinet-3d.js           # 結果画面の3D筐体
│   ├── favicon.ico / apple-touch-icon.png / icon-512.png
│   ├── server.ps1              # 旧ローカルサーバー（未使用）
│   └── README.md
├── backend/                    # バックエンド（FastAPI）
│   ├── app/                    # main / search / db / geocode / hotpepper など
│   ├── tests/                  # pytest
│   ├── requirements.txt / requirements-dev.txt
│   └── README.md
├── 基本設計書.md                # アプリの基本設計
├── インフラ基本設計.md          # AWSインフラの基本設計
├── バックエンド仕様書.md        # APIの仕様
├── フロントエンド内容.md
├── フローチャート.md
├── デザインガイドライン.md
└── 画像追加済_めしガチャ_サービス・技術構成概要_(8).pptx
```

## ローカルで動かす

### バックエンド（FastAPI）

```powershell
cd sotsugyo-project\backend
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements-dev.txt
$env:HOTPEPPER_API_KEY = "取得したホットペッパーグルメAPIキー"
.\.venv\Scripts\python -m uvicorn app.main:app --reload --port 8000
```

`http://127.0.0.1:8000/` を開くと、バックエンドが配信する画面とAPIを同じオリジンで確認できます。APIキーが未設定でも画面とAPIサーバーは起動しますが、店舗検索APIは503を返します。

テストは `backend/` で次のコマンドを実行します。

```powershell
.\.venv\Scripts\python -m pytest
```

### フロントエンドだけ確認する

```powershell
cd sotsugyo-project\meshi-gacha
py -m http.server 8000
```

ブラウザーで `http://localhost:8000` を開きます。Three.jsをESモジュールとして読み込むため、`index.html` を直接開くのではなくHTTPサーバーを使ってください。詳しくは [meshi-gacha/README.md](./meshi-gacha/README.md) を確認してください。

## デプロイ

`main` ブランチへのpushでGitHub Actionsが動きます。

- `ci.yml`：バックエンドのテスト（pytest）とフロントの構文チェック（`node --check`）。
- `deploy.yml`：テスト通過後、フロントをS3へ同期してCloudFrontのキャッシュを無効化し、EC2で `git pull`・依存関係の更新・サービスの再起動・ヘルスチェックを行います。`meshi-gacha/**`・`backend/**`・`deploy.yml` の変更が対象です。

## API

| メソッド | パス | 内容 |
| --- | --- | --- |
| GET | `/api/health` | 死活確認 |
| GET | `/api/genres` | ジャンル一覧（17件） |
| POST | `/api/shops/search` | 画面が使う店舗検索 |
| POST | `/api/search` | 旧検索（自動緩和・検索ログあり。現在の画面は未使用） |
| POST | `/api/search-logs/{log_id}/selection` | 旧検索で決定した店舗を記録 |
| POST | `/api/history` | 選んだ店を履歴に保存 |
| GET | `/api/history` | Cookieに紐づく直近20件の履歴 |

詳しくは [バックエンド仕様書](バックエンド仕様書.md) と [backend/README.md](./backend/README.md) を確認してください。

## 使用技術とデータ表記

- フロント：Vue 3、Three.js（CDN読み込み）
- バックエンド：Python / FastAPI / SQLAlchemy / SQLite
- インフラ：Amazon Route 53、CloudFront、S3、EC2（東京リージョン）
- 店舗情報：[ホットペッパーグルメ Webサービス](https://webservice.recruit.co.jp/)
- 地名検索：[Nominatim / OpenStreetMap](https://www.openstreetmap.org/copyright) / [Photon](https://photon.komoot.io/)

店舗データはホットペッパーグルメAPIから取得し、データベースに長期保存しません。APIの利用条件に従い、必要なクレジット表記を行ってください。APIキーはサーバー側（環境変数）で管理し、ブラウザーへ公開しません。

## 設計資料

- [基本設計書](基本設計書.md)
- [インフラ基本設計書](インフラ基本設計.md)
- [バックエンド仕様書](バックエンド仕様書.md)
- [デザインガイドライン](デザインガイドライン.md)

## 別のPCで作業を続ける

Macでの環境準備、GitHub経由の同期、直近の相談内容は[作業引き継ぎ](作業引き継ぎ.md)を確認してください。
