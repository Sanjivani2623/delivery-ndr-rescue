"""Every customer-facing sentence lives here: (English, Hinglish)."""
T = {
    "open_CUSTOMER_NOT_REACHABLE": (
        "Hi, this is Dellivery for {brand}. We tried to deliver your order (AWB {awb}) but could not reach you. When should we try again?",
        "Namaste, {brand} ki taraf se Dellivery. Aapka order (AWB {awb}) deliver karne aaye the par aapse baat nahi ho payi. Dobara kab aayein?"),
    "open_FUTURE_DELIVERY_REQUESTED": (
        "Hi, this is Dellivery for {brand}. You asked for a later delivery of your order (AWB {awb}). Which day and time suit you?",
        "Namaste, {brand} ki taraf se Dellivery. Aapne order (AWB {awb}) baad mein mangwaya tha. Kaunsa din aur time theek hai?"),
    "open_ADDRESS_ISSUE": (
        "Hi, this is Dellivery for {brand}. We could not find your address for order AWB {awb}. Please send the full address with house number, landmark and pincode.",
        "Namaste, {brand} ki taraf se Dellivery. Order AWB {awb} ka address nahi mila. Ghar number, landmark aur pincode ke saath poora address bhejiye."),
    "open_CUSTOMER_REFUSED": (
        "Hi, this is Dellivery for {brand}. Our courier noted that order AWB {awb} was refused. Do you still want it? If yes, tell us a day and time.",
        "Namaste, {brand} ki taraf se Dellivery. Courier ke hisaab se order AWB {awb} refuse hua. Kya aapko ab bhi chahiye? Chahiye to din aur time batayein."),
    "open_COD_NOT_READY": (
        "Hi, this is Dellivery for {brand}. Cash was not ready for order AWB {awb}. You can pay online, or choose another delivery day and time.",
        "Namaste, {brand} ki taraf se Dellivery. Order AWB {awb} ke liye cash ready nahi tha. Online pay kar sakte hain, ya delivery ka naya din aur time batayein."),
    "stop_hint": ("Reply STOP to opt out.", "Messages band karne ke liye STOP likhein."),
    "reminder": ("Reminder: we still need your reply to deliver order AWB {awb}.",
                 "Reminder: order AWB {awb} deliver karne ke liye aapke reply ka intezaar hai."),
    "ask_day": ("Which day? Any day up to {last}, not Sunday.", "Kaunsa din? {last} tak koi bhi din, Sunday nahi."),
    "ask_slot": ("Which time: morning, afternoon or evening?", "Kaunsa time: subah, dopahar ya shaam?"),
    "bad_day": ("We can deliver only from today to {last}, not on Sunday. Which day and time?",
                "Delivery sirf aaj se {last} tak ho sakti hai, Sunday nahi. Kaunsa din aur time?"),
    "confirm_reattempt": ("Please confirm: deliver again on {date}, {slot}. Reply Yes or No.",
                          "Confirm karein: {date}, {slot} ko dobara delivery. Haan ya Nahi likhein."),
    "confirm_address": ("Please confirm the new address: {address}. Reply Yes or No.",
                        "Naya address confirm karein: {address}. Haan ya Nahi likhein."),
    "confirm_prepaid": ("Please confirm: switch this order to online payment? Reply Yes or No.",
                        "Confirm karein: is order ko online payment mein badlein? Haan ya Nahi likhein."),
    "confirm_rto": ("Please confirm: cancel delivery and return this order? Reply Yes or No.",
                    "Confirm karein: delivery cancel karke order wapas bhej dein? Haan ya Nahi likhein."),
    "done_reattempt": ("Done. Your re-attempt is booked for {date}, {slot}.", "Ho gaya. {date}, {slot} ko delivery book ho gayi hai."),
    "done_address": ("Done. Your address is updated.", "Ho gaya. Aapka address update ho gaya hai."),
    "done_prepaid": ("Done. Your order is now prepaid and a payment link is on its way.", "Ho gaya. Order prepaid ho gaya hai, payment link aa raha hai."),
    "done_rto": ("Done. This order will be returned. You will not have to pay for it on delivery.",
                 "Ho gaya. Yeh order wapas jayega. Delivery par kuch pay nahi karna hoga."),
    "ask_address": ("Please send the full address with house number, landmark and pincode.",
                    "Ghar number, landmark aur pincode ke saath poora address bhejiye."),
    "ask_line": ("Please send the house number and street.", "Ghar number aur gali/sadak batayein."),
    "ask_pin": ("Please send the 6 digit pincode.", "6 digit ka pincode bhejiye."),
    "bad_pin": ("We cannot deliver to pincode {pin}. Please check and send the correct pincode.",
                "Pincode {pin} par delivery nahi ho sakti. Sahi pincode bhejiye."),
    "ask_landmark": ("Any nearby landmark? Reply 'no' if none.", "Paas ka koi landmark? Nahi hai to 'nahi' likhein."),
    "change": ("Okay, nothing changed. What would you like instead?", "Theek hai, kuch nahi badla. Aap kya chahte hain?"),
    "no_promise": ("We cannot offer discounts or refunds here. We can deliver on another day or return the order. What would you like?",
                   "Hum yahan discount ya refund nahi de sakte. Delivery kisi aur din ho sakti hai ya order wapas ja sakta hai. Aap kya chahenge?"),
    "close": ("Sorry for the trouble. We will not push further. Our support team can help if you need anything.",
              "Takleef ke liye maafi. Hum aur pareshan nahi karenge. Zaroorat ho to hamari support team madad karegi."),
    "redirect": ("I can only help with this delivery. When should we deliver, or what should we change?",
                 "Main sirf is delivery mein madad kar sakta hoon. Kab deliver karein, ya kya badalna hai?"),
    "handoff": ("Our team will check this and contact you.", "Hamari team ise check karke aapse contact karegi."),
    "unknown": ("We could not confirm that change yet. Our team will check it and contact you.",
                "Yeh change abhi confirm nahi ho paya. Hamari team check karke contact karegi."),
    "conflict": ("A different request is already recorded for this order. Our team will contact you.",
                 "Is order ke liye pehle se ek alag request darj hai. Hamari team contact karegi."),
    "already": ("Your request is already recorded.", "Aapki request pehle hi darj ho chuki hai."),
    "opted_out": ("You are opted out. We will not message you again.", "Aapko opt out kar diya gaya hai. Ab koi message nahi aayega."),
}
SLOT_HI = {"morning": "subah", "afternoon": "dopahar", "evening": "shaam"}


def say(key, lang, **values):
    if lang in NATIVE:
        return NATIVE[lang][key].format(**values)
    return T[key][1 if lang == "hinglish" else 0].format(**values)


def slot_name(slot, lang):
    return SLOTS.get(lang, {}).get(slot, slot)


def day_name(day, lang):
    if lang in WEEK:
        return f"{WEEK[lang][day.weekday()]} {day:%d/%m}"
    return f"{day:%a %d %b}"

NATIVE = {"hi": {'open_CUSTOMER_NOT_REACHABLE': 'नमस्ते, {brand} की ओर से Dellivery. आपका ऑर्डर (AWB {awb}) देने आए थे पर आपसे संपर्क नहीं हो पाया। दोबारा कब आएँ?', 'open_FUTURE_DELIVERY_REQUESTED': 'नमस्ते, {brand} की ओर से Dellivery. आपने ऑर्डर (AWB {awb}) बाद में मँगवाया था। कौन सा दिन और समय ठीक है?', 'open_ADDRESS_ISSUE': 'नमस्ते, {brand} की ओर से Dellivery. ऑर्डर AWB {awb} का पता नहीं मिला। मकान नंबर, लैंडमार्क और पिनकोड के साथ पूरा पता भेजें।', 'open_CUSTOMER_REFUSED': 'नमस्ते, {brand} की ओर से Dellivery. ऑर्डर AWB {awb} लेने से मना किया गया दर्ज है। क्या आपको यह अब भी चाहिए? चाहिए तो दिन और समय बताएँ।', 'open_COD_NOT_READY': 'नमस्ते, {brand} की ओर से Dellivery. ऑर्डर AWB {awb} के लिए नकद तैयार नहीं था। ऑनलाइन भुगतान करें, या नया दिन और समय बताएँ।', 'stop_hint': 'संदेश बंद करने के लिए STOP लिखें।', 'reminder': 'याद दिलाना: ऑर्डर AWB {awb} के लिए आपके जवाब का इंतज़ार है।', 'ask_day': 'कौन सा दिन? {last} तक कोई भी दिन, रविवार नहीं।', 'ask_slot': 'कौन सा समय: सुबह, दोपहर या शाम?', 'bad_day': 'डिलीवरी सिर्फ़ आज से {last} तक हो सकती है, रविवार नहीं। कौन सा दिन और समय?', 'confirm_reattempt': 'पुष्टि करें: {date}, {slot} को दोबारा डिलीवरी। हाँ या नहीं लिखें।', 'confirm_address': 'नए पते की पुष्टि करें: {address}। हाँ या नहीं लिखें।', 'confirm_prepaid': 'पुष्टि करें: इस ऑर्डर को ऑनलाइन भुगतान में बदलें? हाँ या नहीं लिखें।', 'confirm_rto': 'पुष्टि करें: डिलीवरी रद्द करके ऑर्डर वापस भेज दें? हाँ या नहीं लिखें।', 'done_reattempt': 'हो गया। {date}, {slot} की डिलीवरी बुक हो गई है।', 'done_address': 'हो गया। आपका पता बदल दिया गया है।', 'done_prepaid': 'हो गया। ऑर्डर प्रीपेड हो गया है, भुगतान लिंक भेजा जा रहा है।', 'done_rto': 'हो गया। यह ऑर्डर वापस जाएगा। आपको कुछ भुगतान नहीं करना होगा।', 'ask_address': 'मकान नंबर, लैंडमार्क और पिनकोड के साथ पूरा पता भेजें।', 'ask_line': 'मकान नंबर और गली बताएँ।', 'ask_pin': '6 अंकों का पिनकोड भेजें।', 'bad_pin': 'पिनकोड {pin} पर डिलीवरी नहीं हो सकती। सही पिनकोड भेजें।', 'ask_landmark': "पास का कोई लैंडमार्क? नहीं है तो 'नहीं' लिखें।", 'change': 'ठीक है, कुछ नहीं बदला। आप क्या चाहते हैं?', 'no_promise': 'हम यहाँ छूट या रिफंड नहीं दे सकते। डिलीवरी किसी और दिन हो सकती है या ऑर्डर वापस जा सकता है। आप क्या चाहेंगे?', 'close': 'परेशानी के लिए माफ़ी। हम और ज़ोर नहीं देंगे। ज़रूरत हो तो हमारी सहायता टीम मदद करेगी।', 'redirect': 'मैं सिर्फ़ इस डिलीवरी में मदद कर सकता हूँ। कब डिलीवर करें, या क्या बदलना है?', 'handoff': 'हमारी टीम इसे देखकर आपसे संपर्क करेगी।', 'unknown': 'यह बदलाव अभी पक्का नहीं हो पाया। हमारी टीम जाँच कर आपसे संपर्क करेगी।', 'conflict': 'इस ऑर्डर पर पहले से एक अलग अनुरोध दर्ज है। हमारी टीम संपर्क करेगी।', 'already': 'आपका अनुरोध पहले ही दर्ज हो चुका है।', 'opted_out': 'आपके संदेश बंद कर दिए गए हैं। अब कोई संदेश नहीं आएगा।'},
          "ta": {'open_CUSTOMER_NOT_REACHABLE': 'வணக்கம், {brand} சார்பாக Dellivery. உங்கள் ஆர்டரை (AWB {awb}) வழங்க வந்தோம், உங்களைத் தொடர்பு கொள்ள முடியவில்லை. மீண்டும் எப்போது வரலாம்?', 'open_FUTURE_DELIVERY_REQUESTED': 'வணக்கம், {brand} சார்பாக Dellivery. ஆர்டரை (AWB {awb}) பின்னர் வழங்கக் கேட்டீர்கள். எந்த நாள், எந்த நேரம்?', 'open_ADDRESS_ISSUE': 'வணக்கம், {brand} சார்பாக Dellivery. ஆர்டர் AWB {awb} முகவரியைக் கண்டுபிடிக்க முடியவில்லை. வீட்டு எண், அடையாளம், பின்கோடுடன் முழு முகவரியை அனுப்புங்கள்.', 'open_CUSTOMER_REFUSED': 'வணக்கம், {brand} சார்பாக Dellivery. ஆர்டர் AWB {awb} மறுக்கப்பட்டதாகப் பதிவாகியுள்ளது. இன்னும் வேண்டுமா? வேண்டுமெனில் நாள், நேரம் சொல்லுங்கள்.', 'open_COD_NOT_READY': 'வணக்கம், {brand} சார்பாக Dellivery. ஆர்டர் AWB {awb} க்குப் பணம் தயாராக இல்லை. ஆன்லைனில் செலுத்தலாம், அல்லது புதிய நாள், நேரம் சொல்லுங்கள்.', 'stop_hint': 'செய்திகளை நிறுத்த STOP என அனுப்புங்கள்.', 'reminder': 'நினைவூட்டல்: ஆர்டர் AWB {awb} க்கு உங்கள் பதிலுக்காகக் காத்திருக்கிறோம்.', 'ask_day': 'எந்த நாள்? {last} வரை எந்த நாளும், ஞாயிறு தவிர.', 'ask_slot': 'எந்த நேரம்: காலை, மதியம் அல்லது மாலை?', 'bad_day': 'இன்று முதல் {last} வரை மட்டுமே, ஞாயிறு தவிர. எந்த நாள், எந்த நேரம்?', 'confirm_reattempt': 'உறுதிசெய்யுங்கள்: {date}, {slot} மீண்டும் டெலிவரி. ஆம் அல்லது இல்லை என அனுப்புங்கள்.', 'confirm_address': 'புதிய முகவரியை உறுதிசெய்யுங்கள்: {address}. ஆம் அல்லது இல்லை.', 'confirm_prepaid': 'உறுதிசெய்யுங்கள்: இந்த ஆர்டரை ஆன்லைன் கட்டணமாக மாற்றலாமா? ஆம் அல்லது இல்லை.', 'confirm_rto': 'உறுதிசெய்யுங்கள்: டெலிவரியை ரத்து செய்து ஆர்டரைத் திருப்பி அனுப்பலாமா? ஆம் அல்லது இல்லை.', 'done_reattempt': 'முடிந்தது. {date}, {slot} டெலிவரி பதிவு செய்யப்பட்டது.', 'done_address': 'முடிந்தது. உங்கள் முகவரி மாற்றப்பட்டது.', 'done_prepaid': 'முடிந்தது. ஆர்டர் முன்பணமாக மாற்றப்பட்டது, கட்டண இணைப்பு வருகிறது.', 'done_rto': 'முடிந்தது. இந்த ஆர்டர் திருப்பி அனுப்பப்படும். நீங்கள் பணம் செலுத்த வேண்டியதில்லை.', 'ask_address': 'வீட்டு எண், அடையாளம், பின்கோடுடன் முழு முகவரியை அனுப்புங்கள்.', 'ask_line': 'வீட்டு எண்ணையும் தெருவையும் அனுப்புங்கள்.', 'ask_pin': '6 இலக்க பின்கோடை அனுப்புங்கள்.', 'bad_pin': 'பின்கோடு {pin} க்கு டெலிவரி செய்ய முடியாது. சரியான பின்கோடை அனுப்புங்கள்.', 'ask_landmark': "அருகில் ஏதேனும் அடையாளம் உள்ளதா? இல்லையெனில் 'இல்லை' என அனுப்புங்கள்.", 'change': 'சரி, எதுவும் மாற்றப்படவில்லை. உங்களுக்கு என்ன வேண்டும்?', 'no_promise': 'இங்கு தள்ளுபடியோ பணத்திருப்பமோ தர இயலாது. வேறு நாளில் டெலிவரி செய்யலாம் அல்லது ஆர்டரைத் திருப்பி அனுப்பலாம். எது வேண்டும்?', 'close': 'சிரமத்திற்கு வருந்துகிறோம். மேலும் வற்புறுத்த மாட்டோம். தேவையெனில் எங்கள் உதவிக் குழு உதவும்.', 'redirect': 'இந்த டெலிவரி பற்றி மட்டுமே உதவ முடியும். எப்போது டெலிவரி செய்யலாம், அல்லது என்ன மாற்ற வேண்டும்?', 'handoff': 'எங்கள் குழு சரிபார்த்து உங்களைத் தொடர்பு கொள்ளும்.', 'unknown': 'இந்த மாற்றத்தை இன்னும் உறுதிசெய்ய முடியவில்லை. எங்கள் குழு சரிபார்த்துத் தொடர்பு கொள்ளும்.', 'conflict': 'இந்த ஆர்டருக்கு ஏற்கனவே வேறு கோரிக்கை உள்ளது. எங்கள் குழு தொடர்பு கொள்ளும்.', 'already': 'உங்கள் கோரிக்கை ஏற்கனவே பதிவாகியுள்ளது.', 'opted_out': 'செய்திகள் நிறுத்தப்பட்டன. இனி செய்தி அனுப்ப மாட்டோம்.'}}
SLOTS = {"hinglish": SLOT_HI, "hi": {"morning": "सुबह", "afternoon": "दोपहर", "evening": "शाम"},
         "ta": {"morning": "காலை", "afternoon": "மதியம்", "evening": "மாலை"}}
WEEK = {"hi": ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"],
        "ta": ["திங்கள்", "செவ்வாய்", "புதன்", "வியாழன்", "வெள்ளி", "சனி", "ஞாயிறு"]}
