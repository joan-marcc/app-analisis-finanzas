"""Las pruebas nunca tocan tus datos ni tus copias: usan carpetas temporales."""

import os
import tempfile

_TEMPORAL = tempfile.TemporaryDirectory(prefix="yosa-pruebas-")
os.environ["YOSA_DATOS"] = os.path.join(_TEMPORAL.name, "datos")
os.environ["YOSA_COPIAS"] = os.path.join(_TEMPORAL.name, "copias")
