-- 로그 레벨을 level 필드에 넣는다 (debug, info, warn, error). efk 인덱스 템플릿의 level(keyword)
-- 같은 규칙을 orbit-gitops 클러스터 Fluent Bit의 노드 journald(node.journal)에도 쓴다 (orbit-gitops#125). 고칠 때 같이 고친다
--
-- 많은 서비스가 오류도 journald 우선순위 6(info)으로 남기고 레벨은 본문에만 적는다 (orbit-infrastructure#187).
-- 그래서 본문에서 먼저 찾고, 없으면 우선순위로 정한다.
--   1. ECS JSON의 log.level (Elasticsearch 서버 로그 파일)
--   2. 본문 첫머리
--      klog          E1209 17:53:28.597984 ...           (k3s 내부 컴포넌트. I W E F)
--      대괄호        2026-12-11T09:50:08.086+0900 [WARN]  (vault)
--                    [2026-12-10T18:37:34.187+09:00][WARN ][plugins...]  (kibana)
--      머리말        WARNING: ...                         (JVM 시작 메시지 등)
--   3. 본문 안 (먼저 나오는 쪽)
--      logfmt        level=error, level="warn"            (k3s, grafana, prometheus, alertmanager, node-exporter)
--      JSON          "level":"warn"                       (k3s 내장 etcd)
--   4. journald 우선순위 (syslog.priority): 0~3 error, 4 warn, 5·6 info, 7 debug
-- 알 수 없는 값(예 level=foo)은 버리고 다음 규칙으로 넘어간다. 아무것도 없으면 level을 붙이지 않는다

local normalize = {
  trace = "debug", debug = "debug", dbug = "debug",
  info = "info", notice = "info",
  warn = "warn", warning = "warn",
  error = "error", err = "error", eror = "error",
  fatal = "error", panic = "error", dpanic = "error",
  crit = "error", critical = "error", alert = "error", emerg = "error",
}

local klog = { I = "info", W = "warn", E = "error", F = "error" }

local priority = {
  ["0"] = "error", ["1"] = "error", ["2"] = "error", ["3"] = "error",
  ["4"] = "warn", ["5"] = "info", ["6"] = "info", ["7"] = "debug",
}

local function known(word)
  if word == nil then return nil end
  return normalize[string.lower(word)]
end

local function from_message(msg)
  local k = string.match(msg, "^([IWEF])%d%d%d%d %d%d:%d%d:%d%d")
  if k then return klog[k] end

  local v = known(string.match(msg, "^%S+%s+%[(%a+)%]"))            -- vault
    or known(string.match(msg, "^%[[^%]]*%]%[(%a+)%s*%]"))            -- kibana
    or known(string.match(msg, "^(%u+):%s"))                          -- WARNING:
  if v then return v end

  -- logfmt과 JSON은 본문 어디에나 올 수 있어서, 먼저 나오는 쪽을 쓴다
  -- %f[%w]: 앞이 글자가 아닌 곳에서 시작하는 level만 (loglevel= 등은 건너뜀)
  local lp, _, lv = string.find(msg, "%f[%w]level=\"?(%a+)")
  local jp, _, jv = string.find(msg, "\"level\"%s*:%s*\"(%a+)\"")
  if lp and jp then
    if lp < jp then return known(lv) or known(jv) end
    return known(jv) or known(lv)
  end
  return known(lv) or known(jv)
end

function set_level(tag, timestamp, record)
  local level = known(record["log.level"])

  local msg = record["message"]
  if level == nil and type(msg) == "string" then
    level = from_message(msg)
  end

  if level == nil then
    local p = record["syslog.priority"]
    if p ~= nil then level = priority[tostring(p)] end
  end

  if level == nil then return 0, timestamp, record end
  record["level"] = level
  return 2, timestamp, record
end
