import sys, json
sys.path.insert(0,r"G:\智能家居集成\天猫精灵")
import importlib.util
spec = importlib.util.spec_from_file_location("const", r"G:\智能家居集成\天猫精灵\custom_components\tmall_genie\const.py")
const = importlib.util.module_from_spec(spec); spec.loader.exec_module(const)
# 用临时包加载 api（相对导入需要包上下文）
import types
pkg = types.ModuleType("tmall_genie"); pkg.__path__=[r"G:\智能家居集成\天猫精灵\custom_components\tmall_genie"]
sys.modules["tmall_genie"]=pkg
sys.modules["tmall_genie.const"]=const
spec2 = importlib.util.spec_from_file_location("tmall_genie.api", r"G:\智能家居集成\天猫精灵\custom_components\tmall_genie\api.py")
api = importlib.util.module_from_spec(spec2); sys.modules["tmall_genie.api"]=api; spec2.loader.exec_module(api)
n,e = api._rsa_public_numbers(const.LOGIN_RSA_PUBKEY)
print("modulus bits", n.bit_length(), "e", e)
enc = api.rsa_encrypt_password("hello123")
print("cipher b64 len", len(enc))
print("sign", api.mtop_sign("tok","123","23699722",'{"a":1}'))
print("utdid", api.gen_utdid(), len(api.gen_utdid()))
dev = api.normalize_device({"devId":"d1","alias":"客厅灯","devName":"球泡灯","devType":"灯","devTypeEn":"light","productKey":"pk1","onlineState":"1","properties":{"powerstate":"1","brightness":80}})
print(json.dumps({k:v for k,v in dev.items() if k!="raw"}, ensure_ascii=False))
print(api.device_label(dev))
print(api.collect_properties(dev["raw"], {"properties":{"mode":"cold"}}))
