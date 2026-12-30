import logging
logging.disable(logging.CRITICAL)
from androguard.core.apk import APK
a=APK(r"G:\智能家居集成\天猫精灵\天猫精灵.apk")
xml=a.get_android_manifest_axml().get_xml()
open(r"G:\智能家居集成\天猫精灵\tools\dump\AndroidManifest.xml","wb").write(xml)
print(len(xml))
