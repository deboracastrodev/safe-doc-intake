"""Os geradores do corpus ficam em ferramentas/, fora de qualquer pacote."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent / "ferramentas"))
