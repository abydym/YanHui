// Entirely fictional. Only the Vite demo mode loads this module.
const letters = [
  [
    "南山观测组",
    "今夜，山上见",
    "20:16",
    "见字好。\n\n山里的雨停了。刚才去平台转了一圈，西边还有薄云，天顶已经透出几颗星。照这个势头，后半夜能开穹顶。\n\n上回你问起的那颗变星，今晚正好能接着拍。旧的测光表我带上了，等这一轮数据出来，我们把两条光变曲线叠在一起看看。\n\n山下末班车九点半发车。要是赶不上，回封信给我，我去接你。\n\n山上风大，记得带件外套。\n\n林川",
  ],
  [
    "沈青",
    "寄回两张底片",
    "18:42",
    "上次在海边拍的胶卷洗出来了。我挑了两张寄给你，周末留意一下信箱。",
  ],
  ["白露书店", "你订的《星图》到店了", "16:20", "书已到店，会为你留到月底。"],
  [
    "叶舟",
    "Re: 十二月的读书会",
    "14:05",
    "我想读谈冬夜的那一段。你来选下一篇，好吗？",
  ],
  [
    "天文社",
    "本周五的观测记录",
    "11:38",
    "新一批观测记录已整理好，周五一起复核。",
  ],
  [
    "河岸编辑部",
    "冬季来稿已收到",
    "10:12",
    "谢谢来信。稿件收到，校样会在下周发给你。",
  ],
  [
    "陆遥",
    "沿江的那条小路",
    "09:40",
    "路边的银杏落了一地。你上次落在这里的书，我已经寄出了。",
  ],
  ["图书馆", "馆藏预约通知", "08:15", "预约的书已经归还，可以前来借阅。"],
];
const data = letters.map(([name, title, time, text], i) => ({
  id: "1." + (i + 1),
  name,
  to: "letter" + (i + 1) + "@example.org",
  title,
  time: "2026-12-18 " + time,
  text,
  size: 2100,
  unread: i === 1 || i === 3,
  star: i === 0 || i === 4,
}));
const boxes = {
  inbox: data,
  sent: [
    {
      ...data[3],
      title: "十二月的读书会",
      text: "今年最后一次读书会，你想读哪一篇？",
      unread: false,
    },
  ],
  drafts: [
    {
      ...data[0],
      title: "Re: 今夜，山上见",
      text: "晚些时候见。我会带上上次的星图。",
      star: false,
    },
  ],
};
const drafts = new Map<string, object>();
export function respond(input: object) {
  const q = input as import("./Compose").Draft & { op: string; id: string };
  if (q.op === "edit") return drafts.get(q.id);
  if (q.op === "send" || q.op === "save") {
    const key = crypto.randomUUID();
    const target = q.op === "send" ? boxes.sent : boxes.drafts;
    target.unshift({
      ...data[0],
      id: key,
      title: q.subject,
      name: q.to || "未填收件人",
      to: q.to,
      text: q.text,
      star: false,
    });
    if (q.draft) boxes.drafts = boxes.drafts.filter((x) => x.id !== q.draft);
    if (q.op === "save") drafts.set(key, q);
    return { state: q.op === "send" ? "sent" : "saved" };
  }
  const { op, box, id } = input as {
    op: string;
    box: keyof typeof boxes;
    id?: string;
  };
  const items = boxes[box];
  if (op === "list")
    return { compose: true, items, page: 0, pages: 1, total: items.length };
  return {
    text: items.find((m) => m.id === id)?.text || "",
    editable: drafts.has(q.id),
    clipped: false,
    other: 0,
    html: false,
  };
}
