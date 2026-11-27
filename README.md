# 地方风味实训笔记的能力核对与补练

地方风味训练小组的课堂笔记、观察表和课程资源。菜名与学员均为虚构演练情境。

## 资料

`materials/` 保存本地合成资料，每行是一个 UTF-8 JSON 对象。业务记录编号只在所在文件中唯一。各来源文书保持原有措辞，便于按原文定位。

一次练习的时间为连续分钟。补练时段由每份课单单独给出可用范围。教学观察按 at 排序；复核只改变文字指明的事实。

### competencies.jsonl

字段为 `id`、`label`、`must`、`prerequisite`、`standard`。课程要求中 must 表示必备能力。standard 描述须能观察到的过程或结果。前置项均引用本表能力编号。

### sessions.jsonl

字段为 `id`、`learner`、`minutes`、`station`、`slots`。同一堂补练对每位学员的预约限制。工位只有一个且由全班共用，窗口以共同开课后的分钟计，半开区间。

### drills.jsonl

字段为 `id`、`label`、`minutes`、`station`、`before`、`covers`、`how`。课程已有练习选项。before 为必须先具备的能力，covers 为教员观察成功后可记录的能力。排补练时覆盖是计划，能力事实仍以实际观察为准。

### notes.jsonl

字段为 `id`、`learner`、`kind`、`at`、`ref`、`prose`。同一学员的原始叙述。kind 为笔记、自述或教师观察，ref 为引用或复核目标。未指向记录时为 null。

### assignments.jsonl

字段为 `id`、`learner`、`phase`、`at`、`drills`、`detail`。教员已致学员或暂留内部的补练记录。drills 为收到的练习标识，不代表已经练过。

## 资料核对

运行环境使用 Python 3.11.2 和标准库。进入项目目录运行以下命令，读取全部交接文件并核对字段、记录编号和资料引用。

```sh
python3 -m unittest discover -s tests -v
```
