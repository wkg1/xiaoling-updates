"""Local capability questions, distinct from searches about networking."""
import re

# Only classify a whole short utterance built from capability words. An
# unrecognised topic (a program, person, website, router, etc.) disqualifies it.
NET=re.compile(r'联网|连网|上网|联上网|连上网|网络|互联网|外网|因特网|在线搜索|访问网页|浏览网页|查网|网页搜索|搜索网页|上得了网|连得上网|连不连得上网')
TRY=re.compile(r'测一测|测下|测一下|测试|检测|试一试|试试看|试试|试一下|试下|试一次|试一遍|验证|自检|检查|试用|体验|实测|试着|看一看|看一下|看下|看看|确认一下|确认下|感受一下|试$')
# Prefer complete words (无法 before 无, 如何 before 如). Possessive matching
# keeps processing bounded even for repeated voice transcripts.
WORDS="""
我 你 咱们 自己 给 帮 请问 请 问一下 问问 麻烦 让 把 的 就 先 再 又 那 一下 一次 一遍 下 看 来 去 试
说 告诉 回答 显示 发现 觉得 想 知道 看到 看见 意识到 感觉到 感受到 识别到 识别 为啥 为什么 怎么 还是 但是 却 到底 明明 真的 怎么回事 什么情况
当前 目前 现在 此时 刚刚 刚才 刚 之前 以前 已经 已 一直 仍然 依然 还 总是 老是 在 这边 这里 这次 这个 那个 一个 一项 新
加上 加入 增加 添加 加 赋予 提供 安装 升级 接入 配置 设置 开通 开启 打开 启用 允许 开 关掉 关闭 关 切换到 调成 变成 改成
接通 接上 连上 连接 连 到 上 通 接 用 访问 使用 具备 具有 拥有 支持 有 无 没有 没 是否 能够 能否 能 可以 可否 可 行 会 好 不能 无法 没法 不 是
只 纯 离线 在线 本地 实时 正常 成功 生效 权限 能力 功能 模式 状态 开关 按钮 服务 选项 查询 搜一下 搜索 搜 查一下 查 资料 信息 点 些 东西 外部
了 啊 呀 呢 吗 么 嘛 吧 啦 着 过 咋样 怎样 怎么样 如何 可用 随便 随意
"""
FILL=re.compile(r'(?:'+ '|'.join(sorted(WORDS.split(),key=len,reverse=True))+r'|[,.!?，。！？、：:~ ])++')
RETRY=re.compile(r'(?:(?:那就|那|现在|好啊|好的|好|行|可以|请|你|帮我|给我|去|再|直接|来|就|赶紧|实际|重新|[，, ])*+)(?:试试看|试试|试一下|试一试|试下|试一次|试一遍|测试|检测|实测|验证|检查|看一下|看看|测一下|试)(?:一下|一次|一遍|吧|看|呢|啊|呀|嘛|了)*+')
NO_CONTACT=re.compile(r'(?:不要|别|不准|先不|禁止|不用|无需|不必|不需要|不许|拒绝|勿)(?:你|再|去|真的?|实际|向外|对外|尝试|发送|发出?|进行|任何|网络|访问|外部|自动|直接|用|做|发起|帮我)*+(?:测试|请求|试|联网|上网|检测|访问|查网|搜索|查询|看网页|发|传|网页|网站|外网)|只在本地|(?:仅看|只看|只问|只检查|只查|只要告诉我)(?:下|一下|你的|你|现在|当前|联网|网络|的)*+(?:开关|状态|能否联网|能不能上网|能不能联网)')
DENIAL=re.compile(
    r'(?:我|作为.{0,12}?(?:助手|模型)|本助手|本模型)[^。！？\n]{0,60}?(?:无法|不能|不会|没有|不具备|不支持|没法|无权|不能够|未被授权|不可以)[^。！？\n]{0,26}?(?:联网|上网|互联网|网络访问|访问网络|在线搜索|外网|访问网页|浏览网页)'
    r'|(?:我|作为)[^。！？\n]{0,28}(?:纯离线|只能离线|离线助手|离线模型)')
FALSE_RESULT=re.compile(r'我(?:刚才|刚刚|刚|已经|已|确实|成功|为你|帮你|通过|在|用|了|的|亲自|联网|上网|网络|网页|在线|搜索|查询|检测|测试|检查|验证|过)*+(?:查到|搜到|访问了|连通了|实测|找到了|检索到)|联网(?:测试|检测)(?:成功|通过)')

def about_access(text):
    """Narrow fallback for first-person claims in free-form dialogue."""
    return bool(text and len(text)<=240 and NET.search(text)
                and re.search('你|助手|模型|联网功能|联网开关',text)
                and not re.search('翻译|转述|复述|仿写|改写|写一|故事|台词|代码|程序|脚本|举例|文案|发言[:：]|[\x60“”「」]',text))

def access_intent(text,context=False):
    """Return status (no I/O) or probe (fixed public test), never a toggle."""
    if len(text)>96:return ''
    if context and RETRY.fullmatch(text):return 'probe'
    if not NET.search(text):return ''
    if text in ('网络搜索','网页搜索','搜索网页','联网查询','联网搜索','上网搜索'):return ''
    if re.match(r'^(?:你|帮我|给我|请|能|可以|能否)*+(?:联网|上网|网上)(?:搜|查|检索|找)',text) and not re.search(r'(?:东西|一下|资料|信息)?(?:试试看|试试|试一试|试一下)$',text):
        return ''
    if NO_CONTACT.search(text):
        if re.search('开关|状态|功能|能力|权限|联网.{0,4}开启|能联网|能上网',text):
            return 'status'
        return ''
    words=TRY.sub('',NET.sub('',text))
    if words and not FILL.fullmatch(words):return ''
    if TRY.search(text):
        if re.search('不想|不让|不可以|不进行|没有让|先别|不用|不要|不需要|未开启|为什么|为何|怎么回事',text):return 'status'
        if re.search(r'(?:开关|按钮|选项|设置|状态)(?:是否|有没有|是|有|打开|开|开启|关闭|关|了|没|吗|呢|的|着|正常|怎么样|如何|怎样|么|呀|啊|吧)*+$',text) and not re.search(r'实测|试试|试一下|测试|检测|试一试',text):
            return 'status'
        return 'probe'
    if re.match(r'^(?:请|帮我|给我|你|可以)*+(?:查|搜索|搜|查询)',text) and not re.search('开关|状态|权限|能力',text):
        return ''
    return 'status'

def status_message(online):
    if online:
        return '联网查询已开启。我可以查公开资料、天气和新闻，也能读公开网页。要确认现在是否能连通，可以说“测试联网”。'
    return '目前是离线模式，联网查询已关闭。点击对话上方的“联网”开关，或打字发送“开启联网”，就能查公开资料。'
