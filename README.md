# 青禾配音教室

讲师从当天同一句台词的两个录音修订备课。教务核对同稿、同声道及有效时长，将相同的匿名内容分别发行到两台试听机。学生可离线选件试听，教务联网收取实听首执和点评，讲师按应收清单签册。目录增加新修订后仍按原册复查。

## 运行

使用 Python 3.11 标准库，所有 HTTP 入口监听 `127.0.0.1`。在项目根目录分别启动教务和两台试听机，路径可按需替换为各自的数据库文件。首次启动建表，后续打开原库保留数据。启动时不会导入样例。

```sh
python3 -B -m reviews.office_http --db office.sqlite3 --port 8700
python3 -B -m listening.desk_http --db desk-z.sqlite3 --desk-id desk-z --port 8701
python3 -B -m listening.desk_http --db desk-a.sqlite3 --desk-id desk-a --port 8702
```

平台提供完整回归入口。演示使用独立临时库和自动分配的环回端口，通过实际请求展示等界发行、双台实听、点评入册及新修订后的旧册查询。

```sh
python3 -B check_project.py
python3 -B -m unittest tests.test_issue.TestIssue.test_exact_tolerance tests.test_book.TestBook.test_fixed_source
```

双件盲听比较的运行清单使用 `check_handoff.py`：核验入口先跑完整回归再演练换台与原台先听完两个比较例，演示入口只演练比较例并输出两份讲评册。

```sh
python3 -B check_handoff.py --with-regression
python3 -B check_handoff.py
```

## 双件盲听比较

`POST /rounds` 增加可选 `"mode":"comparison"`，省略时仍是普通轮。比较发行在原响应上增加 `comparison_id`，两席匿名包各带一份含 `comparison_id`、席位号和离线验签密钥的 `comparison` 信息，普通轮的包保持原字段。

起办台（第一席）先实听任一件即产生带 `comparison_id` 和 `step`（首件为 `1`）的正式首执；首件交付后可在起办台实听余件（`step` 为 `2`，带 `previous_receipt_id`），或 `POST /rounds/{round_id}/handoff` 取得签名交接件，两项互斥，后办的一项返回 `409`。接办台（第二席）把原交接件放进试听请求的 `handoff` 字段，教务和起办台停机时也能离线核验并只交付余件；无凭件、凭件错配、选错余件或重复兑现均返回 `409`，跨台余件首执另带原 `handoff` 对象。试听和交接沿用本站请求号，同号同参复领原响应、重开同样适用，异参返回 `409`。

教务逐件 `hearing-import` 原首执，可乱序收件。比较点评 `POST /rounds/{round_id}/reviews` 传 `review_id`、按实听顺序排列的两个 `receipt_ids` 和 `content`，两笔须分属同次比较的第一步、第二步且件号相异、第二步接续首件，跨台另核对原交接件，欠证或错配返回 `409`。比较讲评册的每行含 `review` 和按实听顺序排列的两笔 `hearings`（各含 `seat`、原 `receipt` 和固定 `source`），首签即冻结，重开按原册号取回。普通轮的单件点评、签册和旧册查询保持原格式。


## 备课、试听及收课

1. 教务 `POST /takes` 接收 `take_id`、`revision_id`、`script_id`、`source_ref`、`sample_rate`、`channels`、`segment` 和 `frames`。`segment` 传 `start`、`end` 两个帧下标，`frames` 的每个子数组按声道顺序提供整数采样。`201` 返回录音号和修订号。非法帧、参数、区段或改变已有修订返回 `422`。同一录音可追加该台词的新修订，同一原件引用可由多个修订共同使用，原件数据保持固定。
2. 教务 `POST /rounds` 接收 `round_id`、按匿名件位置排列的 `revision_ids`、按席位排列的 `desk_ids` 和 `tolerance_ms`。修订与台标识均须各有两个不同值。时长为 `1000 × (end − start) / sample_rate` 毫秒，区段包含起点、排除终点。精确比较时长差绝对值与 JSON 十进制容差，上界可取。缺修订、台词或声道不合、参数无效或超容差返回 `422`，不写发行记录。占用已有轮号返回 `409`。`201` 返回 `round_id` 和按席序排列的 `bundles`，件号为 X、Y。包由 `bundle_id`、`round_id`、`desk_id` 和 `items` 组成，每件只含 `item_id`、`sample_rate`、`channels` 和剪出的 `frames`。
3. 向每台 `POST /bundles` 提交各自完整的原包。`201` 返回 `round_id`、`bundle_id`。错台或改变已载包返回 `409`，原样重载保留实听记录。一台可同时持有多个轮次的包。
4. 在试听台 `POST /rounds/{round_id}/listen`，传 `request_id`、`item_id`。`200` 返回含帧的 `item` 和 `receipt`。首执含 `receipt_id`、`request_id`、`round_id`、`desk_id`、`bundle_id` 和 `item_id`。请求号在本站范围内唯一，原样重投返回原结果，改轮或改件 `409`，缺包或件 `404`。服务以本站提交的正式交付记录记实听。按本站 `GET /listen-receipts/{request_id}` 取原首执，响应只含交付记录，未实听返回 `404`。
5. 在教务 `POST /rounds/{round_id}/hearing-import` 提交试听台返回的原首执对象。该入口面向可信教务或台端操作员。`200` 返回已收 `receipt_id`，同一记录可重导。与路径、发行包或既有首执冲突返回 `409`。教务登记的是实际提交的记录范围。
6. 教务 `POST /rounds/{round_id}/reviews` 接收 `review_id`、`item_id`、`receipt_id`、`content`。已导入的同轮同件首执才可认领。`201` 返回含轮号的原点评记录，证据缺失、错配或原点评号改参返回 `409`。
7. 教务 `POST /rounds/{round_id}/books` 接收 `book_id` 和非空、无重复的 `expected_review_ids`。缺任一应收点评或实听返回 `409`，同号可补齐重办。`201` 返回固定讲评册，行按原发行席位、X/Y 及点评号排序。每行包含席位、匿名件、点评、首执和固定来源。同册号和同轮同清单可复领，变更返回 `409`。
8. 追加录音修订后，教务 `GET /books/{book_id}` 仍按首签快照返回原册。未知册号返回 `404`。POST 请求使用 JSON 对象，结构无效返回 `422`。

## 样例

`samples/classroom.json` 是单声道备课样例。`takes` 的每条记录将 `frame_count` 和 `first_sample` 展开为 `frames`，第 `i` 帧为 `[first_sample + i]`，替换这两个样例字段后即可作为登记请求。两份区段分别为 320 帧 / 16000 Hz 和 200 帧 / 8000 Hz，对应 20 和 25 毫秒。用 `round` 中的 5 毫秒容差发行，两台 X 首帧为 `[-160]`，Y 首帧为 `[420]`。第二份末帧下标改为 221 时是 25.125 毫秒，仍用 5 毫秒容差会拒绝发行。

`samples/stereo.json` 提供可直接提交的两份完整登记请求和发行请求。试听 X 应得到 `[[3,30],[4,40],[5,50]]`。收课可在甲台听 X、乙台听 Y，导入两份首执后各提一条点评。反序提交应收清单，原册仍先列甲席。完整回归同时检查丢失响应后重开、错误归属、欠评和目录追加修订。
