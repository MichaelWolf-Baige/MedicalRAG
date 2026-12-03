"""在本机隐藏输入并保存 Tavily 密钥；密钥不进入日志或发布包。"""
import getpass
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

def validate_api_key(key):
    key = key.strip()
    if not key or any(char.isspace() for char in key):
        raise ValueError("API Key 不能为空或包含空白字符。")
    if not key.startswith("tvly-") or key.count("tvly-") != 1:
        raise ValueError("请只粘贴一份完整的 Tavily API Key；检测到格式错误或重复粘贴。")
    return key

def save_api_key(path, key):
    key = validate_api_key(key)
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    lines = [line for line in lines if line.partition("=")[0].strip() != "TAVILY_API_KEY"]
    lines.append("TAVILY_API_KEY=" + key)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

def main():
    print("在 Tavily 控制台获取 API Key；输入不会显示，也不会写入日志。")
    print("输入不会回显，也不会显示星号。请只粘贴一次，然后按回车。")
    print("将尝试一次 basic 搜索验证接口，会使用一次搜索额度；验证通过后才保存。")
    try:
        key = validate_api_key(getpass.getpass("Tavily API Key: "))
    except (ValueError, EOFError, KeyboardInterrupt) as error:
        print("配置取消或输入无效。" if not isinstance(error, ValueError) else str(error))
        return 1
    from medrag.config import Settings
    from medrag.search import TavilySearch
    settings = Settings.from_env()
    result = TavilySearch(key, settings.search_timeout, settings.search_results, settings.search_proxy).search("WHO hypertension")
    if result.status not in {"ok", "empty"}:
        print("验证未通过，未修改配置：", result.status, result.detail)
        return 1
    save_api_key(ROOT / ".env", key)
    print("接口验证成功，密钥已保存到本机 .env。", result.detail)
    if result.sources:
        print("返回参考资料：", result.sources[0].title)
    print("窗口将重启本项目服务以读取新配置。")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
