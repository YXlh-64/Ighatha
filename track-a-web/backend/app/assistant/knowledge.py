"""Approved workflow text, revision 1. Each action maps to an existing workspace route."""

ARTICLES = {
    "donations": (
        "offer",
        "List each product and its condition, then choose how and when to hand it over. The receiving association reviews the offer.",
        "أضف كل مادة وحالتها ثم حدّد مكان التسليم ووقته. تراجع الجمعية عرضك.",
    ),
    "enroll": (
        "enroll",
        "Open volunteer enrollment in Contributions, choose an association and send your application. You can donate while it is under review.",
        "افتح طلب التطوع في المساهمات واختر الجمعية وأرسل الطلب. يمكنك التبرع أثناء المراجعة.",
    ),
    "qualifications": (
        "tasks",
        "Declare your skill and any qualification reference in your profile. The association checks it before marking it verified.",
        "أضف المهارة ومرجع المؤهل في ملفك. تراجع الجمعية التصريح قبل اعتماده.",
    ),
    "availability": (
        "tasks",
        "Open My tasks to update your availability. Review your profile to set the end of your availability window.",
        "افتح مهامي لتحديث توفرك. حدّد نهاية فترة التوفر في ملفك.",
    ),
    "missions": (
        "tasks",
        "Open the assigned mission, review its status and use its available actions to record progress. Confirm physical deliveries separately.",
        "افتح المهمة المسندة وراجع حالتها وسجّل تقدمها من الإجراءات المتاحة. أكّد التسليم الفعلي بشكل منفصل.",
    ),
    "assessments": (
        "families",
        "Open the household or area assessment, record what you observed and distinguish received assistance from outstanding needs.",
        "افتح تقييم الأسرة أو المنطقة وسجّل الملاحظات وميّز بين المساعدة المستلمة والاحتياجات المتبقية.",
    ),
    "stock": (
        "warehouse",
        "Ask for balances across your warehouses or name a location for its stock. Inspect handovers before posting stock.",
        "اسأل عن المخزون في جميع مستودعاتك أو اذكر موقعاً للاطلاع على مخزونه. افحص المواد المستلمة قبل تسجيل المخزون.",
    ),
    "transfers": (
        "transfers",
        "Review the requesting and receiving sites, product and quantity. Source reservation, dispatch and destination receipt are separate steps.",
        "راجع المستودعين والمادة والكمية. الحجز والإرسال وتأكيد الاستلام خطوات منفصلة.",
    ),
    "sos": (
        "request",
        "Use Request help to report a need. A transport receipt confirms arrival of the message. Check intervention status separately.",
        "استخدم طلب المساعدة للإبلاغ عن الحاجة. يؤكد إيصال النقل وصول الرسالة. تابع حالة التدخل بشكل منفصل.",
    ),
    "offline": (
        "request",
        "The Android app can save an SOS offline. Nearby devices can relay it. Delivery and intervention depend on later contact.",
        "يحفظ تطبيق أندرويد النداء دون إنترنت وتنقله الأجهزة القريبة. يتوقف التسليم والتدخل على اتصال لاحق.",
    ),
    "admin": (
        "admin",
        "Review association and access applications in Administration. Open each application before recording a decision.",
        "راجع طلبات الجمعيات والصلاحيات في الإدارة وافتح كل طلب قبل تسجيل القرار.",
    ),
}
HOME = {
    "personal": "donations",
    "coordinator": "inbox",
    "warehouse": "warehouse",
    "field": "field",
    "responder": "emergency",
    "admin": "admin",
}


def localized(lang, en, ar):
    return ar if lang == "ar" else en
