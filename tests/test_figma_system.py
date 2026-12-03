"""Offline acceptance for the read-only Figma collector, audit gates and upgrade routing."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest

from test_image_acceptance import module, SKILLS, upgrade

SCRIPT = SKILLS / "ui-design/scripts/figma_audit.py"
AUDIT = module("figma_audit_tests", SCRIPT)
SAMPLES = Path(__file__).parent / "fixtures/figma-system"

def sample(name):
    return json.loads((SAMPLES / f"{name}.json").read_text())

def cli(*args):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)

class SavedAudit(unittest.TestCase):
    def test_designer_evidence_and_text_style_repair(self):
        data = sample("designer")
        errors, notes = AUDIT.check(data)
        self.assertEqual(len(errors), 1)
        self.assertRegex(errors[0], "587 текстов без стиля .*S-8, S-9")
        self.assertTrue(any("BPMN task shape" in row and "focus" in row for row in notes))
        del data["screen"]["issues"]["unstyledText"]
        self.assertEqual(AUDIT.check(data)[0], [])

    def test_previous_shape_has_eleven_independent_errors(self):
        data = sample("before-system")
        errors, notes = AUDIT.check(data)
        self.assertEqual(len(errors), 11)
        for text in ("коллекции","space/","Tailwind","focus/ring","семь вариантов","состояния","Input",
                     "заливок","текстов","именем","автовёрстки"):
            self.assertTrue(any(text in row for row in errors), text)
        self.assertTrue(any("вне раздела" in row for row in notes))
        self.assertEqual(len(AUDIT.check(data, library=True)[0]), 4)
        saved = SAMPLES / "before-system.json"
        original = saved.read_bytes()
        result = cli("check", saved)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Ошибки (11)", result.stdout)
        self.assertIn("Замечания", result.stdout)
        self.assertEqual(saved.read_bytes(), original)

    def test_error_on_unreadable_or_empty_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "evidence.json"
            for content in ("no", "{}", '[]'):
                path.write_text(content)
                self.assertEqual(cli("check", path, "--library").returncode, 2)
            data = sample("designer")
            data["screenFrames"] = 0
            path.write_text(json.dumps(json.dumps(data)))
            self.assertIn("страница экранов", cli("check", path).stdout)

    def test_cell_axes_alias_target_and_user_contrast_decision(self):
        data = sample("designer")
        data["screen"]["issues"].clear()
        button = next(s for s in data["sets"] if s["name"] == "Button")
        button["axes"]["variant"].remove("link")
        input_set = next(s for s in data["sets"] if s["name"] == "Input")
        input_set["axes"]["state"].remove("readonly")
        data["variables"]["rawSemantic"] = 1
        data["variables"]["roles"].remove("warning-muted")
        data["fileKey"] = "temporary-file"
        pair = dict(mode="Light", fg="primary-foreground", bg="primary", colors=[[1,1,1,1],[.5,.5,.5,1]],
                    ratio=3.98, target=4.5)
        data["contrast"] = [pair]
        errors, _ = AUDIT.check(data)
        self.assertEqual(len(errors), 5)
        saved = {"fileKey":data["fileKey"], "keep":[dict(pair, reason="Владелец подтвердил сохранение цвета")]}
        errors, notes = AUDIT.check(data, decisions=saved)
        self.assertEqual(len(errors), 4)
        self.assertTrue(any("владельца" in n for n in notes))
        pair["colors"] = [[0,0,0,1],[.1,.1,.1,1]]
        self.assertEqual(len(AUDIT.check(data, decisions=saved)[0]), 5)
        with self.assertRaises(ValueError):
            AUDIT.check(data, decisions=dict(saved,fileKey="other"))

    def test_read_only_code_runs_on_immutable_scene(self):
        result = cli("js", "--screens","1-2","--components","3:4","--tokens","5-6","--file-key","fixture")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotRegex(result.stdout, r'\b(createVariable|createFrame|setValueForMode|setBoundVariable|detachInstance|appendChild|setPluginData|remove)\s*\(')
        self.assertNotEqual(cli("js","--screens","x;").returncode, 0)
        runner = r"""
const fs = require("node:fs"), vm = require("node:vm");
const code = fs.readFileSync(0,"utf8");
const raw = id => ({id, name:"neutral/"+id, variableCollectionId:"p", resolvedType:"COLOR",
  scopes:[], valuesByMode:{v:{r:.5,g:.5,b:.5,a:1}}});
const alias = name => ({id:name,name,variableCollectionId:"s",resolvedType:"COLOR",scopes:["ALL_FILLS"],
  valuesByMode:{l:{type:"VARIABLE_ALIAS",id:"500"}},codeSyntax:{WEB:"var(--"+name+")"}});
const text = {name:"Подпись",type:"TEXT",textStyleId:"",fills:[{type:"SOLID",visible:true}]};
const shape = {name:"Линия",type:"LINE",strokes:[{type:"SOLID",boundVariables:{color:{id:"500"}}}]};
const frame = {name:"S-3 · Запрос",type:"FRAME",layoutMode:"NONE",children:[text,shape]};
const section = (children) => ({name:"Раздел",type:"SECTION",children});
const page = (id,name,children) => ({id,name,children,loadAsync:async()=>{}});
const root = {children:[page("1:2","Экраны студии",[section([frame])]),
  page("3:4","UI",[section([])]),page("5:6","Токены",[section([])])]};
const figma = {root, mixed:Symbol(), variables:{
  getLocalVariableCollectionsAsync: async()=>[{name:"Primitives",id:"p",defaultModeId:"v"},
                                              {name:"Semantic",id:"s",modes:[{name:"Light",modeId:"l"}]}],
  getLocalVariablesAsync: async()=>[raw("500"),alias("foreground"),alias("background")]},
  getLocalTextStylesAsync:async()=>[],getLocalEffectStylesAsync:async()=>[]};
function freeze(x) {
  if (x && typeof x==="object") {Object.values(x).forEach(freeze); Object.freeze(x);}
  return x;
}
vm.runInNewContext("(async()=>{'use strict';"+code+"})()", {figma:freeze(figma)})
  .then(out=>process.stdout.write(out)).catch(e=>{console.error(e);process.exitCode=1;});
"""
        run = subprocess.run(["node","-e",runner], input=result.stdout, text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        data = json.loads(run.stdout)
        self.assertEqual(data["screenFrames"],1)
        self.assertEqual(data["screen"]["issues"], {"nonAL":1,"hexFill":1,"unstyledText":1,"primitiveStroke":1})
        self.assertEqual(data["screen"]["affected"]["unstyledText"], ["S-3"])
        self.assertEqual(data["contrast"][0]["ratio"], 1)
        self.assertEqual(data["variables"]["rawSemantic"],0)
        bad_ring = runner.replace("getLocalEffectStylesAsync:async()=>[]",
                                  'getLocalEffectStylesAsync:async()=>[{name:"focus/ring",effects:[]}]')
        output = subprocess.check_output(["node","-e",bad_ring], input=result.stdout,text=True)
        self.assertIn("Кольцо фокуса не соответствует стилю 2 + 2 px", json.loads(output)["diagnostics"]["errors"])
        large = runner.replace("getLocalEffectStylesAsync:async()=>[]",
                               'getLocalEffectStylesAsync:async()=>Array(1200).fill({name:"тень 🌿 образца"})')
        def read_part(number):
            js = cli("js","--screens","1:2","--components","3:4","--tokens","5:6","--part",str(number))
            return subprocess.check_output(["node","-e",large], input=js.stdout,text=True)
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            first = read_part(1)
            for i in range(1,json.loads(first)["total"]+1):
                path = Path(tmp) / f"part-{i}.json"
                path.write_text(first if i == 1 else read_part(i))
                paths.append(path)
            self.assertEqual(len(AUDIT.evidence(paths[::-1])["styles"]["effects"]),1200)
            with self.assertRaises(ValueError):
                AUDIT.evidence(paths[1:])
            changed = json.loads(first)
            changed["payload"] += " "
            paths[0].write_text(json.dumps(changed))
            with self.assertRaises(ValueError):
                AUDIT.evidence(paths)

    def test_upgrade_is_specific_to_the_same_product_register(self):
        row = next(c for c in json.loads(upgrade.CHANGES.read_text()) if c["id"] == "figma-system")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base = root / "documentation/ui"
            base.mkdir(parents=True)
            def register(area, author, audited):
                folder = base / area
                folder.mkdir(exist_ok=True)
                f = folder / "frames-register.md"
                f.write_text(f"- **Кадры рисует:** {author}\n" + ("- **Система в Figma:** проверена\n" if audited else ""))
            self.assertFalse(upgrade.holds(root,row["applies"]))
            register("first","дизайнер",False)
            self.assertFalse(upgrade.holds(root,row["applies"]))
            register("second","ui-design",True)
            self.assertFalse(upgrade.holds(root,row["behind"]))
            register("third","ui-design",False)
            self.assertTrue(upgrade.holds(root,row["behind"]))
            register("third","ui-design",True)
            self.assertFalse(upgrade.holds(root,row["behind"]))

    def test_builder_to_theme_handoff(self):
        docs = (SKILLS / "frontend-design/references/figma-system.md").read_text()
        for term in ("Primitives","Semantic","4.5:1","3:1","focus/ring","7 × 4 × 6","readonly",
                     "INSTANCE_SWAP","50%","Dialog content/","ARIA","холст:","auto layout","🎨 Tokens"):
            self.assertIn(term, docs)
        for agent in ("figma-opus","figma-sonnet"):
            role = tomllib.loads((SKILLS.parent / f"agents/{agent}.toml").read_text())
            self.assertIn("figma-system.md", role["developer_instructions"])
        for skill, term in (("frontend/SKILL.md","INSTANCE_SWAP"),("plan/references/writer.md","MODE system"),
                            ("ui-design/SKILL.md","figma_audit.py check"),("ui-design/references/system-mode.md","before changing any node"),
                            ("ui-design/references/frames-register.md","Система в Figma"),
                            ("executor-catalog/references/figma-packet.md","MODE system"),
                            ("pipeline/references/keep-after-compaction.md","contrast decisions")):
            self.assertIn(term,(SKILLS / skill).read_text())
