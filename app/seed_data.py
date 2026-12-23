"""Synthetic demo data for ShopCare.

Everything here is fake: 12 mock orders, their logistics events and a small self-written
after-sales policy corpus. No real customer data or company policy is used.
"""
from __future__ import annotations

ORDERS = [
    dict(order_id="ORD-20261222-001", product="无线蓝牙耳机", category="数码", amount=299.00,
         ordered_at="2026-12-21", delivered_at="2026-12-22", status="delivered", opened=1,
         phone_last4="8821", return_window_days=7),
    dict(order_id="ORD-20261219-002", product="冬季加绒卫衣", category="服饰", amount=159.00,
         ordered_at="2026-12-18", delivered_at="2026-12-20", status="delivered", opened=0,
         phone_last4="4056", return_window_days=7),
    dict(order_id="ORD-20261210-003", product="智能手表", category="数码", amount=899.00,
         ordered_at="2026-12-09", delivered_at="2026-12-12", status="delivered", opened=1,
         phone_last4="1593", return_window_days=7),
    dict(order_id="ORD-20261222-004", product="声波电动牙刷", category="个护", amount=199.00,
         ordered_at="2026-12-22", delivered_at=None, status="shipped", opened=0,
         phone_last4="7788", return_window_days=7),
    dict(order_id="ORD-20261220-005", product="丹东草莓礼盒", category="生鲜", amount=89.00,
         ordered_at="2026-12-19", delivered_at="2026-12-20", status="delivered", opened=1,
         phone_last4="3142", return_window_days=7),
    dict(order_id="ORD-20261215-006", product="不锈钢保温杯", category="家居", amount=79.00,
         ordered_at="2026-12-14", delivered_at="2026-12-16", status="delivered", opened=0,
         phone_last4="9210", return_window_days=7),
    dict(order_id="ORD-20261223-007", product="机械键盘", category="数码", amount=399.00,
         ordered_at="2026-12-23", delivered_at=None, status="paid", opened=0,
         phone_last4="6504", return_window_days=7),
    dict(order_id="ORD-20261201-008", product="羊毛围巾", category="服饰", amount=229.00,
         ordered_at="2026-11-29", delivered_at="2026-12-01", status="delivered", opened=0,
         phone_last4="2277", return_window_days=7),
    dict(order_id="ORD-20261218-009", product="儿童绘本套装", category="图书", amount=128.00,
         ordered_at="2026-12-17", delivered_at="2026-12-19", status="delivered", opened=1,
         phone_last4="8433", return_window_days=7),
    dict(order_id="ORD-20261221-010", product="手机钢化膜", category="数码", amount=29.90,
         ordered_at="2026-12-20", delivered_at="2026-12-21", status="delivered", opened=0,
         phone_last4="6001", return_window_days=7),
    dict(order_id="ORD-20261213-011", product="精品咖啡豆", category="食品", amount=68.00,
         ordered_at="2026-12-12", delivered_at="2026-12-15", status="delivered", opened=1,
         phone_last4="5512", return_window_days=7),
    dict(order_id="ORD-20261205-012", product="便携蓝牙音箱", category="数码", amount=349.00,
         ordered_at="2026-12-03", delivered_at="2026-12-07", status="delivered", opened=0,
         phone_last4="3321", return_window_days=7),
]

# order_id -> logistics timeline (newest last)
LOGISTICS = {
    "ORD-20261222-001": [
        ("2026-12-21 18:30", "郑州", "商家已发货，快递已揽收"),
        ("2026-12-22 08:10", "郑州转运中心", "包裹已到达转运中心"),
        ("2026-12-22 15:20", "收货地址", "已签收，签收人：本人"),
    ],
    "ORD-20261219-002": [
        ("2026-12-18 19:05", "杭州", "商家已发货，快递已揽收"),
        ("2026-12-20 11:40", "收货地址", "已签收，签收人：本人"),
    ],
    "ORD-20261210-003": [
        ("2026-12-09 17:20", "深圳", "商家已发货，快递已揽收"),
        ("2026-12-12 10:15", "收货地址", "已签收，签收人：本人"),
    ],
    "ORD-20261222-004": [
        ("2026-12-22 20:05", "郑州", "商家已发货，等待快递揽收"),
        ("2026-12-23 06:40", "郑州分拨中心", "包裹已离开分拨中心，发往收货城市，预计 2026-12-24 送达"),
    ],
    "ORD-20261220-005": [
        ("2026-12-19 21:10", "丹东", "生鲜专线已揽收，冷链运输中"),
        ("2026-12-20 09:05", "收货地址", "已签收，签收人：本人"),
    ],
    "ORD-20261215-006": [
        ("2026-12-14 16:20", "义乌", "商家已发货，快递已揽收"),
        ("2026-12-16 14:05", "收货地址", "已签收，签收人：本人"),
    ],
    "ORD-20261201-008": [
        ("2026-11-29 18:00", "呼和浩特", "商家已发货，快递已揽收"),
        ("2026-12-01 13:30", "收货地址", "已签收，签收人：本人"),
    ],
    "ORD-20261218-009": [
        ("2026-12-17 20:10", "北京", "商家已发货，快递已揽收"),
        ("2026-12-19 09:25", "收货地址", "已签收，签收人：本人"),
    ],
    "ORD-20261221-010": [
        ("2026-12-20 17:15", "深圳", "商家已发货，快递已揽收"),
        ("2026-12-21 12:00", "收货地址", "已签收，签收人：本人"),
    ],
    "ORD-20261213-011": [
        ("2026-12-12 19:30", "昆明", "商家已发货，快递已揽收"),
        ("2026-12-15 11:20", "收货地址", "已签收，签收人：本人"),
    ],
    "ORD-20261205-012": [
        ("2026-12-03 18:45", "深圳", "商家已发货，快递已揽收"),
        ("2026-12-07 16:30", "收货地址", "已签收，签收人：本人"),
    ],
}

ARTICLES = [
    dict(doc_id="KB-001", title="7天无理由退货规则", content=(
        "适用范围：大部分商品自签收之日起7天内，商品完好、不影响二次销售，可申请无理由退货。"
        "数码类商品已拆封的，不支持7天无理由退货，但存在质量问题可按质量保障政策处理。"
        "生鲜类商品不支持7天无理由退货。食品类商品拆封后不支持无理由退货。"
        "定制类、已激活的虚拟商品不适用无理由退货。无理由退货运费一般由买家承担，另有运费险的除外。"
    )),
    dict(doc_id="KB-002", title="发货与物流说明", content=(
        "现货订单通常在付款后24小时内发货，预售订单以商品页面说明为准。发货后可凭订单号查询物流轨迹。"
        "包裹运输途中不支持直接退款，可联系快递拒收，或签收后按退货流程申请。"
        "质量问题退换货的运费由商家承担；七天无理由退货运费由买家承担，有运费险的按保险规则处理。"
        "已签收订单的预计送达时间以物流页面为准。"
    )),
    dict(doc_id="KB-003", title="退款审核与到账时间", content=(
        "退款申请提交后需要人工审核，一般1-3个工作日完成。审核通过后按原支付渠道退回："
        "第三方支付通常1-3个工作日到账，银行卡通常1-5个工作日到账。系统不会自动退款，"
        "所有退款都需要人工确认；在审批完成前请勿重复提交相同申请。"
    )),
    dict(doc_id="KB-004", title="质量保障与保修", content=(
        "签收后15天内出现非人为损坏的质量问题，可申请退货、换货或维修；需要提供照片或视频等凭证，"
        "并由人工审核确认。超过15天的质量问题按商品保修条款处理，保修期以商品页面或厂商政策为准。"
        "人为损坏、进水、私拆等不在免费保修范围内。"
    )),
    dict(doc_id="KB-005", title="发票开具说明", content=(
        "订单完成后可在订单详情页申请电子发票，一般在1-3个工作日内发送到预留邮箱。"
        "请填写正确的发票抬头和税号；发票开具后不支持随意更改抬头或金额。"
        "平台不提供虚开发票或与实际交易不符的发票。"
    )),
    dict(doc_id="KB-006", title="换货规则", content=(
        "签收后7天内，符合条件的商品可申请换货。质量问题换货的运费由商家承担；"
        "尺码、颜色、款式等非质量原因的换货运费由买家承担。换货申请需要人工审核并确认库存，"
        "审核通过后请按指引寄回原商品。"
    )),
    dict(doc_id="KB-007", title="价格保护说明", content=(
        "大部分自营商品支持签收后7天内的价格保护。申请时需是同一购买渠道、同一商品规格，"
        "且出现实际降价；限时秒杀、优惠券、赠品等特殊活动的处理以活动规则为准。"
        "价格保护申请需要人工审核，审核通过后差价按原支付方式退回。"
    )),
    dict(doc_id="KB-008", title="隐私与账户安全", content=(
        "ShopCare 客服不会索要你的登录密码、短信验证码或银行卡密码，也不会要求你向个人账户转账。"
        "我们只会通过订单号、下单手机号后四位等信息核实订单。请勿向任何人透露验证码；"
        "个人信息仅用于处理售后问题。如遇可疑要求，请立即结束对话并联系官方渠道。"
    )),
    dict(doc_id="KB-009", title="订单修改、取消与拒收", content=(
        "订单未发货时可以申请修改收货地址或取消订单；修改和取消都需要人工审核确认。"
        "已发货订单不能直接修改收货地址，可联系快递尝试改派或拒收。"
        "运输中的包裹拒收后，退款需在物流确认退回后按人工审核流程处理。"
    )),
]

# Small retrieval evaluation set: query -> expected policy document id.
POLICY_EVAL = [
    ("耳机已经拆封了，还能七天无理由退货吗？", "KB-001"),
    ("生鲜草莓可以无理由退货吗？", "KB-001"),
    ("发货后一般多久能到，怎么查物流？", "KB-002"),
    ("退货运费由谁承担？", "KB-002"),
    ("退款审核需要多久，钱多久到账？", "KB-003"),
    ("签收15天内发现质量问题怎么处理？", "KB-004"),
    ("保修期多久，人为损坏保修吗？", "KB-004"),
    ("怎么申请电子发票？", "KB-005"),
    ("尺码不合适可以换货吗？", "KB-006"),
    ("签收后多久可以申请价格保护？", "KB-007"),
    ("客服会索要短信验证码吗？", "KB-008"),
    ("还没发货的订单能改地址或取消吗？", "KB-009"),
]
