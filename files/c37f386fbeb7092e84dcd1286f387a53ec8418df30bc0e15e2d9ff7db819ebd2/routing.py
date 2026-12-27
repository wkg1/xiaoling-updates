"""Resolve explicit public queries without access to settings, chat history or memory."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from urllib.parse import urlsplit,urlunsplit,unquote,parse_qsl,quote
import ipaddress
import re
import unicodedata
from .access import access_intent,NO_CONTACT

PUNCT=" \t\n\r，,。！？!?：:；;、…~～"
OFFLINE_TEXT='现在是离线模式，尚未发送查询。点击对话上方的“联网”开关即可查网。'
CITY_PROMPT='想查哪个城市的天气？可以直接说城市名。'
SEARCH_PROMPT='想查什么？请说“联网查”加上关键词。'
NO_WEB=re.compile(r'(?:不要|不许|不用|不需要|不想|禁止|拒绝|无需|别再?|不准|先不|暂不|不|关闭|停止|关掉|禁用)(?:再|去|自动|进行|使用|用)?(?:联网|上网|在网上|查网|网搜|网络搜索|搜索|访问网页|浏览网页)|(?:仅|只|用|请)?(?:用)?(?:本地|离线)回答|只用本地|^离线[ ，,：:]')
ENABLE=re.compile(r'^(?:请|帮我|给我|我要|你|现在|把|小灵的|你的)*+(?:切换到?|切到|换成|进入|启动|开启|允许|打开|使用|开始|启用|设置为|开一下|开)(?:一下|你的|小灵的)?(?:联网|网络搜索|网络查询|上网|在线)(?:功能|能力|模式|查询|搜索|开关|查网|吧|一下|了)*+$|^(?:把)?联网(?:模式|功能|查询|搜索)?(?:打开|开启|启用)$')
DISABLE=re.compile(r'^(?:请|帮我|给我|我要|我想|你|现在|把|小灵的|你的)*+(?:切换到?|切到|切回|换成|回到|使用|进入|变成|设置为|开启|打开|用)?(?:纯)?离线(?:功能|模式|吧|一下|了)*$|^(?:请|帮我|给我|你|把|现在|你的)*(?:关掉|关闭|关|停用|禁止|停止|断开|退出|禁用|取消)(?:你的|一下)?(?:联网|网络搜索|网络查询|上网|在线)(?:功能|能力|模式|搜索|开关|吧|一下|了)*$|^(?:把)?联网(?:模式|功能|搜索)?(?:关掉|关闭|停用)$')
STATUS=re.compile(r'^(?:小灵|我问一下|我想问一下|我想知道|请问|你们|你|现在|当前|是否|能不能|可以不可以|可以|不能|会|支持|能否|能|可否|有没有|有|已经|是|还|到底|真的|在|目前|可|为什么|没法|没有|不|具备|可以用|是不是|能不能够)*+(?:联网|离线|上网|访问互联网|访问网络|访问网页|浏览网页|浏览网站|查资料|网络搜索|网络|在线|查网|搜索网页)(?:模式|搜索|查询|搜|资料|信息|东西|怎么样|怎样|如何|帮我|查些什么|查什么|查信息|功能|状态|能力|了吗|了|吗|么|啊|没有|没|嘛|呢|的|还是离线|还是联网|还是在线|查资料|查东西|呀|吧|不|了吗)*+$')
PRIVATE=re.compile(r'(?:密码|验证码|密钥|秘钥|银行卡号|身份证号?|内部报价|内部资料|内部文档|公司内部|内部通知|内网|私密|私人记录|客户名单|保密|工资单|银行卡|私人地址|家庭住址|家庭地址|我的住址|我家地址|手机号码|口令|助记词|(?:我的|你的|小灵的|之前的|我们的|刚才的|所有)(?:聊天|记录|对话|记忆|隐私|账户|账号|文件|历史|通讯录|信息|个人资料|位置|坐标)|我的电脑|屏幕上|剪贴板|本机文件|不限于我|(?:api[_ .-]?key|access[_-]?token|authorization|bearer|password|sessionid|cookie)\s*[=：: ]|sk-[\w-]{8,}|[a-z]:[/\\]|\\\\|/users/|(?:\d[\s-]?){10,}|[\w+.-]+@[\w.-]+\.\w+)',re.I)
FORBIDDEN_KEYS=re.compile(r'(?:^|[_-])(?:auth|key|api[_-]?key|password|passwd|token|credential|code|ticket|secret|session|sid|sig|signature|access|id_token|oauth|jwt|cookie|apikey|authkey)(?:$|[_-])',re.I)
PUBLIC_HELP='请只给出要查询的公开关键词，不要包含账号、密码、私人记录或本机文件路径。'
LINK_HELP='只能读取公开的 HTTPS 网页。请提供不含登录信息、密钥和临时授权的公开链接。'
LOCAL=re.compile(r'^(?:请|能不能|帮我|麻烦你|麻烦|你|给我|一下|能否|先|请你|帮忙)*+(?:记下|记住|记一下|你还记得|你记得|查看(?:长期|自动|短期|手动)?记忆|查看历史|打开工作区|查看窗口|运行|执行|修改|新建|列出|保存为|写个|写一|生成|编个|编写|设置|备份|看看屏幕|查看屏幕|点击|打开计算器)|我的记忆|请记住|工作区|聊天记录|代码块|保存至|我的偏好|你怎么看我|我刚才说|这周我|我这周|我今天|我昨天|最近我|我最近')
PREFIX=re.compile(r'^(?:(?:小灵|请问|请你|请|我想让你|我想知道|我想了解|我想|能告诉我|告诉我|帮我|给我|能不能|能否|可以|麻烦你|麻烦|帮忙|你|能(?=帮|查|搜|上网|联网)|再|先|去|用一下|使用|用(?=必应|百度|网络|网页|互联网|联网))[，, ]*){0,8}+')
TRIGGER=re.compile(r'^(?:(?:联网|上网|去网上|网上|在网上|在线|全网|通过网络|用网络|从网上|网络|必应|百度|用互联网|互联网|网页)(?:帮我|给我|去|在网上|给我在网上|帮忙|先)*+(?:搜一搜|搜一下|查一查|查询一下|查一下|查下|查找|搜索一下|搜索|搜搜|搜|查查|查询|查|找一找|找一下|找找|了解一下|了解|看看|看一下|找|回答|确认一下|核实一下|核实|检索|查询一下|搜下|看下)|(?:联网(?=[ ,:：]|天气|新闻|最新)|查网|网搜|/web\b|百度一下|帮查|查资料|查一下|查一查|查找|查下|搜一搜|搜下|查询一下|搜索一下|搜一下|搜索(?!框|栏|引擎|功能|历史|结果|记录|页面|按钮)|查询(?!功能|记录|历史)|查查|搜搜|找一下|搜(?!狗|狐|索)|查(?!看|收|阅|证|重|找文件|漏|询)))(?:网上|一下关于|一下|一查|有关|关于|一搜|一找)?[，,:： ]*',re.I)
WEATHER=re.compile(r'天气|气温|多少度|会不会下雨|下雨(?:吗|不|么|了没|没有|概率)|下不下雨|有雨吗|会下雨|会下雪|有雪吗|下雪吗|要不要带伞|需要带伞|要带伞|用带伞|冷不冷|热不热|降雨概率|weather',re.I)
NOT_FORECAST=re.compile('天气预报员|天气预报软件|天气预报是|天气预报怎|天气预报的|天气预报原理|天气系统|天气好(?!不|吗|么)|天气(?:非常|实在|真是|还挺|相当|特别|极其|越来越|又|居然|忽然|变|转|有点|这么|那么|晴朗|真好|晴好|真|不错|挺)|天气很|天气不错|天气太|天气不好|天气预报网站|天气网站|天气数据|天气应用|天气插件|天气接口|天气API|影响天气|天气预报准确|心情|写.*天气|天气的成因|水温|体温|发烧|空调|显卡|处理器|CPU|GPU|烤箱|温度计|冰箱|几度电|多少度电|摄氏度是',re.I)
FRESH=re.compile(r'最新(?:的|消息|动态|进展|情况|新闻|资讯|款|版本|发布|价格|政策|一代|数据|报道|有什么)|(?:现在|当天|实时|今天|今日|明天|近期|最近|刚才|这几天|本周|本月|目前|当前).{0,40}(?:行情|金价|价格|股价|新闻|油价|热搜|热点|资讯|票价|市值|汇率|比[赛分]|上映|发布|头条|要闻|有什么新|有哪些新|发生了什么大事|新消息|科技动态|赛程|版本|多少钱|有什么大事)|(?:金价|油价|新闻|汇率|股价|赛程|比分|价格|票价|热搜).{0,12}(?:怎样|多少|今日|实时|现在|目前|今天|最新)|(?:刚刚|最新|实时).{1,14}(?:结果|消息|报道|情况)')
FRESH_LOCAL=re.compile(r'(?:同事|负责人|客户|小区|同学|今天的会议|项目组|团队|同桌|邻居|发给|记录一下|随口|内部|保密|公司里)|最近七天|回顾|帮我回忆|(?:我|我们|家人|室友|同事|孩子|朋友|老婆|老公|同学|父母|姐姐|妹妹|哥哥|弟弟|妈妈|爸爸|闺蜜|男友|女友|客户|联系人)|你还记|自己的|^(?:写|编写|生成)|提醒|记忆|^(?:你的|是什么模型|你是什么)|[“”「」]|假如|假设|比如|举例|示例|例子|意思是|怎么写|怎么说|聊天|隐私|本机|本地文件|日志|[;；\n]')
URL_RE=re.compile(r'https?://[^\s<>"“”「」【】。！；，、]+',re.I)

@dataclass(frozen=True)
class Request:
    kind:str
    query:str=''
    offset:int=0
    days:int=1
    def payload(self):return asdict(self)

def validate_url(raw):
    if not isinstance(raw,str) or not 9<len(raw)<=2048 or re.search(r'[\x00-\x20\x7f\\]',raw):
        raise ValueError(LINK_HELP)
    try:
        parsed=urlsplit(raw)
        host=(parsed.hostname or '').rstrip('.').encode('idna').decode('ascii').lower()
        if (parsed.scheme!='https' or parsed.port not in (None,443) or '@' in parsed.netloc or '%' in parsed.netloc
            or ':' in host or len(host)>253 or '.' not in host or not re.fullmatch(r'[a-z]{2,63}|xn--[a-z0-9-]{2,59}',host.rsplit('.',1)[-1])
            or host.rsplit('.',1)[-1] in {'local','lan','localhost','internal','home','invalid','test','arpa','onion','localdomain'}
            or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?',x) for x in host.split('.'))):
            raise ValueError()
        if any(FORBIDDEN_KEYS.search(k) or re.search(r'token|password|secret|signature|credential|sessionid|apikey|authkey',k,re.I)
               or re.search(r'[\x00-\x1f]|[\w+.-]+@[\w.-]+\.\w+|(?:^|\s)sk-[\w-]{8,}',v,re.I)
               for k,v in parse_qsl(parsed.query,keep_blank_values=True,max_num_fields=60)):
            raise ValueError()
        path=unquote(parsed.path)
        if re.search(r'[\x00-\x1f\\]|/\.{1,2}(?:/|$)|/(?:logout|delete|unsubscribe|signout|reset[-_]password)(?:/|$)',path,re.I):raise ValueError()
        return urlunsplit(('https',host,quote(parsed.path or '/',safe='/%:@-._~!$&()*+,;='),
                           quote(parsed.query,safe='=&?/%:!@$()*+,-._~;'), ''))
    except (ValueError,UnicodeError,OverflowError) as ex:
        raise ValueError(LINK_HELP) from ex

def public_ip(value):
    try:
        addr=ipaddress.ip_address(value.split('%')[0])
        if addr.version==6 and (addr.ipv4_mapped or addr.sixtofour or addr.teredo or addr in ipaddress.ip_network('64:ff9b::/96')):return False
        return bool(addr.is_global and not (addr.is_loopback or addr.is_multicast or addr.is_reserved or addr.is_unspecified or addr.is_link_local or addr.is_private))
    except ValueError:return False

def safe_query(text):
    if not isinstance(text,str) or not text.strip() or len(text)>160 or PRIVATE.search(text) or re.search(r'[\x00-\x1f]|://|www\.|\x60{3}|^\s*[\[\{]',text,re.I):
        raise ValueError(PUBLIC_HELP)
    return text.strip()

def city_query(text):
    clean=re.sub('[ ，,。！？?！]','',text)
    days=1
    offset=2 if '后天' in clean else 1 if re.search('明天|明日|明早|明晚',clean) else 0
    if re.search('一周|7天|七天|几天|未来一星期',clean):days=7
    elif m:=re.search('([二两三四五六2-6])天',clean):
        days={'二':2,'两':2,'三':3,'四':4,'五':5,'六':6}.get(m[1],int(m[1]) if m[1].isdigit() else 3)
    if re.search('昨天|昨日|上周|下周|月底|节|下个月|月\\d|周末|周[一二三四五六日天]|过去|前天|未来(?:[89]|1\\d|十)|大后天',clean):return
    city=re.sub('天气情况|天气预报|天气怎么样|天气如何|温度|预测|预报|如何|什么样|怎么样|怎样|情况|好不好|好(?=[吗么])|现在|当前|今天|今日|明日|明天|明晚|明早|后天|早上|上午|中午|晚上|下午|今晚|今天夜间|未来|这个星期|本周|一周|一星期|最近|这几天|[一二两三四五六七1-7几]天|白天|气候|多少|几度|还会|是否|会不会|会有|会|下雨|下雪|有雨|带伞|要不要|需要|可以|有多热|有多冷|我想知道|我想了解|告诉我|帮我看看|看一下|看下|看看|预告|出门|要带|实时|有没有|目前|一下|[的吧呀吗呢啊么嘛]','',WEATHER.sub('',clean))
    city=re.sub('^(在|请问|查|问一下|查下|给我|当地)|(?:这里|那边|那儿|这边|外面|那里的|当地|那里的话)$','',city)
    city=re.sub(r'^(?:去|到|想去|想知道|我想去|知道|了解)|(?:旅游|出差|游玩|旅行|玩|当地|地区)$','',city)
    if city in ('','我','本市','我位置','这里','我这','这儿','本地','所在城市','所在地','我这边','当前位置','我这里','我家','我所在城市','我所在位置','我这儿','外面'):return Request('clarify',CITY_PROMPT,offset,min(days,7-offset))
    if not re.fullmatch(r'[一-鿿A-Za-z·-]{2,28}',city) or re.search('朋友|同事|爸爸|妈妈|同学|家人|同桌|一起|最近|老婆|老公|哥哥|姐姐|我|怎么|感觉|你|那里|发布|过去|预测|喜欢|地点|想|如果|请|然后|适合|新闻|附近|什么|孩子|上班|气象|提示|变化|天气|城市|建议|写|分析',city):return
    return Request('weather',city,offset,min(days,7-offset))

def time_sensitive(query,original):
    # Most mentions of "today" or "new" are statements. Only short public
    # topics and questions with a clear current-information cue qualify.
    if not FRESH.search(query) or len(query)>72 or PRIVATE.search(query):return False
    if FRESH_LOCAL.search(query.replace('我国','中国')):return False
    if re.search(r'[，,。；;：:\n]|这条|这份|这是|那个|听说|据说|上面|有点|很累|不错|真好|挺好|好看|感觉|想起|看过|看了|参加了|结束了|说的是|翻译|转述|文案|句子|帮忙记',query):
        return False
    if re.search(r'什么|怎么|怎样|如何|哪些|哪[个里天]|几[个点名场]|多少|有没有|有无|为何|能否|为什么|谁|吗$|哪款|好不好|是不是|何时|^(?:看看|看下|看一下|汇总|列一下|介绍一下|说说)',query):
        return True
    if original.strip().endswith(('?','？')) or re.match(r'^(?:告诉我|我想知道|我想了解|请问|想了解)',original):return True
    return bool(re.search(r'(?:最新(?:版本|消息|进展|价格|报道|情况|动态|数据|政策)|金价|油价|行情|票价|股价|价格|市值|赛程|比分|比赛结果|汇率|新闻|热搜|头条|要闻|资讯|热点|科技动态|版本号?|新消息|发布时间)$',query))

def route(text,last='',refs=(),forecast=None,*,name='',access_context=False):
    if not isinstance(text,str):return None
    txt=unicodedata.normalize('NFKC',text).strip(PUNCT)
    if not txt or len(txt)>2300:return None
    if len(txt)>220 and ('://' not in txt or len(URL_RE.findall(txt))!=1):return None
    if name:
        # Strip a direct address only, never a name in a topic or URL.
        txt=re.sub('^'+re.escape(unicodedata.normalize('NFKC',name))+r'[,、 ]+', '',txt,count=1)
    if re.fullmatch(r'(?:你|小灵)?(?:没|没有|不|断了|断开|不连|没有连接)(?:联网|网络|网|互联网)(?:也|还)?(?:可以|能)(?:用|聊天|使用|运行|工作)(?:吗|么|嘛)?',txt):
        return Request('clarify','可以离线使用。聊天、记忆、语音和本机操作都不需要网络，只有查询公开资料时才需要联网。')
    # Questions about internet access are answered from the actual switch,
    # without either contacting a site or asking the model to guess.
    status_text=re.sub(r'(?:连接到?|连上|接入|访问|使用|用)(?:外部)?(?:互联网|网络|因特网|外网)|连接上网|联上网|连网|访问外网','联网',txt)
    status_text=re.sub(r'^(?:小灵[，, ]*|请问一下|请问你|我想问问|想问一下|实时)|(?<=能)实时(?=联网)|(?<=联网)实时(?=搜索|查询)','',status_text)
    status_text=re.sub(r'网络访问权限|外网访问能力|联网权限|上网权限|上网功能','联网能力',status_text)
    if len(txt)<=42 and STATUS.fullmatch(status_text) and re.search('吗|没|能力|状态|呢|能不能|可以吗|能否|是否|么|还是|怎么样|如何',status_text):
        return Request('status')
    if DISABLE.fullmatch(txt) or txt in ('关网','切换离线','退出联网模式','回到离线模式','关闭联网查询','停用联网查询'):return Request('disable')
    if ENABLE.fullmatch(txt) or txt in ('联网','联网模式','开始查网','开启在线搜索','打开网页搜索','联网搜索模式'):return Request('enable')
    if NO_CONTACT.search(txt):return Request('status' if access_intent(txt)=='status' else 'local')
    if NO_WEB.search(txt) or re.search(r'^(?:这次|这回|本次)?(?:请)?(?:仅限本地|离线模式下|不查网|不要搜|不用搜|别搜|别上网|只在本机|不通过网络|不连网|只凭记忆|离线查)',txt):return Request('local')
    if (len(txt)<=42 and STATUS.fullmatch(txt) and txt not in ('搜索网页','联网查询','联网搜索','网络搜索')) or txt in ('你可以联网搜索吗','能上网查东西吗','你有没有联网能力','你能上网吗','现在是联网还是离线','现在是离线还是联网','网络状态','联网状态','你可以联网吗','你能联网吗'):return Request('status')
    if LOCAL.search(txt) and not re.match(r'^(?:请|帮我|给我|小灵|你)*+(?:上网|联网|网搜|搜索|搜一下|查一下|查查|查下|查询|/web)',txt):return None
    if intent:=access_intent(txt,access_context):return Request(intent)
    # If the user supplies a real topic after talking about the switch, run
    # that task. Never include the capability preamble in the outbound query.
    if ',' in txt and not PRIVATE.search(txt):
        intro,topic=txt.split(',',1)
        if access_intent(intro) and topic.strip():
            txt=topic.strip(PUNCT)
    direct_task=re.match(r'^(?:那|请问|你|现在|目前|能不能|能够|可以|能否|能|可不可以|方便|再|帮我|给我|试试|试着|试一下|[ ,])*+(?=(?:上网|联网|在网上|从网上|网上|查一|查下|查询|查查|搜一|搜下|搜搜|搜索))',txt)
    if direct_task and direct_task.end() and TRIGGER.match(txt[direct_task.end():]):
        txt=re.sub(r'(?:好吗|行吗|可以吗|可以么)$','',txt[direct_task.end():]).strip(PUNCT)
    if refs and len(txt)<50 and (m:=re.fullmatch(r'(?:请|帮我|给我|你)*+(?:继续|读|打开|看一下|看看|总结|读一下|详细说说|阅读|分析|展开|介绍|解读|概括|查看|具体说说)++(?:下|一下)?(?:刚才|上面|上次|之前)?(?:的)?第?([一二三四五1-5])(?:个|篇|条|份)(?:来源|网页|页面|链接|文章|结果|新闻)?(?:的内容|说了什么|讲了什么|具体内容)?',txt)):
        idx='一二三四五'.index(m[1]) if m[1] in '一二三四五' else int(m[1])-1
        if idx>=len(refs):return Request('clarify','上次没有这一条来源。')
        return Request('page',validate_url(refs[idx]['url']))
    adapted=PREFIX.sub('',txt,count=1)
    explicit=TRIGGER.match(adapted)
    # A short follow-up can reuse a city that was already queried, never
    # locations inferred from other conversations or from the memory store.
    if forecast and (forecast.get('city') or forecast.get('expired')) and re.fullmatch(r'(?:那|再|再看|那就|再查|查查|看看)?(?:今天|明天|后天|未来[二两三四五六七2-7]天|未来一周)(?:的)?(?:天气|下雨吗|会下雨吗|要带伞吗|气温|会不会下雨)?(?:怎么样|怎样|呢|如何|吗|吧)?',adapted):
        city='' if forecast.get('expired') else safe_query(forecast['city'])
        return city_query(city+re.sub(r'^(?:再看|再查|查查|看看|那就|那|再)','',adapted)+'天气')
    if refs and refs[0].get('kind') in ('中国新闻网','IT之家') and (m:=re.fullmatch('(?:那|再看|再来点|看看)?(科技|财经|国内|国际|综合)(?:的|新闻)?(?:呢|吧)',adapted)):
        return Request('news',m[1])
    found=URL_RE.search(text)
    if found:
        prefix=text[:found.start()].strip(PUNCT)
        surrounding=prefix+' '+text[found.end():]
        if re.search('不要|别去|先别|别查|先不|勿|不用|不要访问|别访问|不要发|不打开|私人|私密|内部链接|授权链接|登录链接|安全链接|重置密码',surrounding):
            return Request('local')
        if not prefix or explicit or re.search('读|看看|看一下|浏览|访问|总结|解释|翻译|打开|提取|概括|介绍|里面|说了什么|讲了什么|分析|整理|查阅|读内容',surrounding):
            if re.search('密码|私密|隐私|私人|别发|不要发|剪贴板',prefix):return Request('clarify',PUBLIC_HELP)
            if len(URL_RE.findall(text))!=1:return Request('clarify','一次请给我一个公开网页链接。')
            return Request('page',validate_url(found[0].rstrip(".,?!？:；;)]）】’'")))
        return None
    if (last==CITY_PROMPT and not explicit and re.fullmatch('[一-鿿A-Za-z· ]{2,16}',txt)
        and (len(txt)<=9 or txt.isascii()) and not PRIVATE.search(txt)
        and not re.search('不要|不用|算了|不查|不想|不知道|没有|你好|你|我|谢谢|换个|取消|别|结束|停|打开|说|讲|怎么|记得|什么|可以|好的|新闻|热点|现在几点|今日|吃饭|再见|拜拜|暂时|联系人|喜欢|住址|同学|刚才|朋友|换话题|下一题|问个|讲个|帮忙|帮我|干嘛|切换|关闭|启动',txt)):
        result=city_query(txt+'天气')
        if result and result.kind=='weather' and forecast and not re.search('明天|今天|后天|一周|未来',txt):
            return Request('weather',result.query,forecast.get('offset',0),forecast.get('days',1))
        if result:return result
    if explicit and re.match('查看(?:当前|所有|这个|文件|目录|窗口|桌面|记忆|历史|记录|屏幕|工作区|本机|本地|.*[.](?:py|txt|js|md))',adapted,re.I):return None
    if explicit:
        query=adapted[explicit.end():].strip(PUNCT)
        if not query or query in ('资料','一下','帮我','帮我查','看看','怎么用','信息','下','吗','一下吗','东西吗','个东西','一个东西','点东西','么','一下吧','可以吗','好吗','新闻吗?'):return Request('clarify',SEARCH_PROMPT)
    else:
        query=adapted or txt
        if FRESH_LOCAL.search(query.replace('我国','中国')) and not re.fullmatch(r'(?:我这边|我这里|我这|我所在城市|我所在位置|我的位置|本地|这里)?(?:今天|明天|后天|现在)?(?:天气怎么样|天气|天气预报|气温|下雨吗|会不会下雨)',query):return None
    if re.fullmatch('(?:我这里|我这|我这边|我所在城市|我所在位置|我的位置|这里|本地)?(?:今天|明天|后天|现在)?(?:天气怎么样|天气|天气预报|气温|下雨吗|会不会下雨)',query):
        return city_query(query)
    if explicit and (PRIVATE.search(query) or re.search('我(?!国)|记忆|聊天记录|工作区|家人|我刚才|剪贴板|屏幕|公司内网|联系人|文件夹|本地文件|本机|账户|个人信息|刚才说|上次提到|刚才聊|之前说|你还记得|保密|[;\n]',query)):
        return Request('clarify',PUBLIC_HELP)
    if WEATHER.search(query) and not NOT_FORECAST.search(query) and not PRIVATE.search(query):
        weather=city_query(query)
        if weather:
            if weather.kind=='weather':safe_query(weather.query)
            return weather
    brief=re.fullmatch(r'(?:请|给我|帮我|播报|读一下|说说|告诉我|看一下|看下|看看|看|整理一下|总结|介绍|来点|来几条|国内|国际|中国|全球|科技(?!资讯)|财经|今日|今天|现在|最近|最新|的|实时|有啥|有什么|有哪些|有|几条|热门|重大|重要|[1-5一二三四五]条)*+(?:新闻|新闻头条|头条新闻|新闻快讯|要闻|热点新闻|新闻摘要|科技资讯|时事新闻)(?:有哪些|是什么|有什么|简报|早报|摘要|头条|都有什么|吗|吧|呢|热点|热榜)*',query)
    if brief:
        section=next((k for k in ('科技','财经','国际','国内') if k in query),'综合')
        return Request('news',section)
    if explicit or time_sensitive(query,text):
        if re.search(r'我的聊天|我[的家]|上面|刚刚说|刚才说|我们说|之前[的说]|你知道的|邮箱|本地记忆|上次提到',query):return Request('clarify',PUBLIC_HELP)
        return Request('search',safe_query(query))
    return None
