from androguard.core.apk import APK
import json,zipfile
p=r"G:\智能家居集成\天猫精灵\天猫精灵.apk"
a=APK(p)
print("PACKAGE:",a.get_package())
print("APPNAME:",a.get_app_name())
print("VERSION:",a.get_androidversion_name(),a.get_androidversion_code())
print("MIN/TARGET SDK:",a.get_min_sdk_version(),a.get_target_sdk_version())
print("MAIN ACTIVITY:",a.get_main_activity())
acts=a.get_activities()
print("NUM ACTS:",len(acts))
for x in acts:
    if any(k in x.lower() for k in ('login','splash','main','webview','user','account','home','device')):
        print("  ACT",x)
z=zipfile.ZipFile(p)
dex=[n for n in z.namelist() if n.endswith('.dex')]
print("DEX:",[(d,z.getinfo(d).file_size) for d in dex])
print("NUM FILES:",len(z.namelist()))
