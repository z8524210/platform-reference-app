#!/bin/bash
# 首次账户向导。禁止把秘密放入外部命令参数、导出变量或调试输出。
set +x +a +v
set -o pipefail
umask 077
unset CDPATH GLOBIGNORE db_pass account_pass pair repeat secret
export LC_ALL=C
shopt -u nocasematch
say() { printf '%s\n' "$*" >&2; }
fail() { say "[FAIL] $*"; exit 2; }
cancel() { say "[取消] 未执行新的开户。已安装密钥保留。"; exit 3; }
help_text() {
    cat <<'HELP'
首次账户初始化 · 仅限已获批的可信本机开发部署
  ./bootstrap.sh                       中文向导（:b 返回，:h 帮助，:q 取消）
  ./bootstrap.sh --jar /绝对路径/app.jar --java /JDK/bin/java --python /venv/bin/python
  ./bootstrap.sh --key-tool /独立工具/auth-key.sh
自动查找 ../server/target、../.local/bootstrap-venv 和同工作空间 Auth 工具。
需要 Bash 3.2+、JDK 17/21、Python 3.9–3.13 和固定驱动。仅 local、127.0.0.1、TLS。
非交互必须显式指定以下各项，标准输入为数据库密码、账户密码各一行 UTF-8，随后 EOF。
  ./bootstrap.sh --non-interactive --confirm --profile local --host 127.0.0.1 \
    --port 3306 --database 库名 --user 专用账号 --approval-dir /批准目录 --keys skip
  或 --keys check --key-dir /有效密钥目录。skip 明确确认稍后补齐密钥。
可选 --java、--python、--jar、--key-tool。所有显式文件路径请用绝对路径。
成功永久关闭门闩。仅创建可登录账户。完成后由 DBA 和部署方撤权。
退出 0 成功，2 参数/环境错误，3 取消，4 明确拒绝，5 结果待核验，6 已提交但清理异常。
详见同目录 README.md。切勿将密码作为参数。
HELP
}

[[ $# != 1 || $1 != --help ]] || { help_text; exit 0; }
[[ $BASH_VERSINFO -gt 3 || ( $BASH_VERSINFO == 3 && ${BASH_VERSINFO[1]} -ge 2 ) ]] || fail "需要 Bash 3.2+"
case $OSTYPE in darwin*|linux*) ;; *) fail "仅支持 macOS 或 Linux" ;; esac
[[ ! -L $0 ]] || fail "请从真实工具目录运行，勿使用脚本软链接"
base=$(cd -P -- "$(dirname -- "$0")" && pwd -P) || fail "无法定位工具目录"
root=${base%/*}
venv=$root/.local/bootstrap-venv
helper=$base/runtime.py
[[ -r $helper && -r $base/check_database.py ]] || fail "工具目录缺少辅助文件"
batch=no confirmed=no step=1 child= attempts=0
java=$(type -P java) python= jar= key_tool=${BOOTSTRAP_KEY_TOOL:-${root%/*}/platform-parent/platform-capability/capability-auth/key-tool/auth-key.sh}
profile= host= port= database= user= directory= keys= key_dir= actor= approval= login= nickname=
seen=' '
while (( $# )); do
    [[ $seen != *" $1 "* ]] || fail "参数重复"
    seen="$seen$1 "
    case $1 in
        --non-interactive) batch=yes ;;
        --confirm) confirmed=yes ;;
        --python|--java|--jar|--key-tool|--key-dir|--approval-dir|--profile|--host|--port|--database|--user|--keys)
            [[ $# -ge 2 && -n $2 && $2 != --* && $2 != *[[:cntrl:]]* ]] || fail "选项值无效，参见 --help"
            case $1 in
                --python) python=$2 ;; --java) java=$2 ;; --jar) jar=$2 ;; --key-tool) key_tool=$2 ;;
                --key-dir) key_dir=$2 ;; --approval-dir) directory=$2 ;; --profile) profile=$2 ;;
                --host) host=$2 ;; --port) port=$2 ;; --database) database=$2 ;; --user) user=$2 ;; --keys) keys=$2 ;;
            esac
            shift ;;
        *) fail "未知选项，参见 --help" ;;
    esac
    shift
done
if [[ $batch == yes ]]; then
    [[ ! -t 0 && $confirmed == yes && $profile == local && $host == 127.0.0.1 && -n $port &&
       -n $database && -n $user && $directory == /* &&
       ( ( $keys == skip && -z $key_dir ) || ( $keys == check && $key_dir == /* ) ) ]] ||
       fail "非交互需要完整配置、外部批准、明确密钥策略、--confirm 和可信输入管道"
else
    [[ -t 0 && -t 2 && $confirmed == no && -z $keys ]] || fail "需要交互终端或显式 --non-interactive，参见 --help"
fi

interrupted() {
    trap '' INT TERM HUP
    if [[ -n $child ]]; then
        kill -TERM "$child" 2>/dev/null
        wait "$child" 2>/dev/null
        say "[警告] 开户阶段中断。结果须由 DBA 核验，禁止重试。"
        exit 5
    fi
    cancel
}
trap interrupted INT TERM HUP
trap 'unset db_pass account_pass pair repeat secret' EXIT

# 只向专用辅助进程传递受限环境。密码由 Bash 内建 printf 通过匿名管道传递。
runtime() { /usr/bin/env -i PATH=/usr/bin:/bin "$python" -I -B -X utf8 "$helper" "$@"; }
ask() {
    local prompt=$1 default=$2 tip=$3
    while :; do
        printf '  %s%s > ' "$prompt" "${default:+ [$default]}" >&2
        IFS= read -r answer || cancel
        case $answer in
            :q) cancel ;;
            :h) say "$tip  :b 返回，:q 取消，自由文本以双冒号输入开头的冒号。"; continue ;;
            :b) step=$back; return 1 ;;
            ::*) answer=${answer#:} ;;
            '') answer=$default ;;
        esac
        [[ $answer != *[[:cntrl:]]* ]] || { say "不接受控制字符"; continue; }
        return 0
    done
}

# 独占新目录，绝不覆盖不完整或已存在的环境。
install_driver() {
    say "仅在以下新环境安装 mysql-connector-python==9.4.0，需要联网，失败后保留现场。"
    say "  $venv"
    ask "确认创建并安装？输入 yes" no "也可改用已有解释器。" || return 1
    [[ $answer == yes ]] || return 1
    [[ ! -L $root/.local && ! -e $venv && ! -L $venv ]] || { say "目标已存在或为链接，请指定其他环境"; return 1; }
    (mkdir -p "$root/.local" && mkdir "$venv" &&
        "$python" -I -m venv "$venv" &&
        "$venv/bin/python" -I -m pip --isolated --disable-pip-version-check install --no-cache-dir \
            --only-binary=:all: --no-deps mysql-connector-python==9.4.0) </dev/null >/dev/null 2>&1 ||
        { say "创建或安装失败，请核对权限、网络及可用 wheel"; return 1; }
    python=$venv/bin/python
}

environment() {
    say "【1/6 运行环境】 $OSTYPE · Bash $BASH_VERSION"
    back=1
    if [[ -z $python ]]; then
        for candidate in "$venv/bin/python" "$(type -P python3)" /usr/bin/python3; do
            [[ -x $candidate ]] || continue
            python=$candidate
            runtime driver </dev/null 2>/dev/null && break
        done
    fi
    if [[ $python != /* || ! -x $python ]] ||
        ! "$python" -I -B -c 'import sys;sys.exit(not (3,9)<=sys.version_info[:2]<=(3,13))' </dev/null 2>/dev/null; then
        [[ $batch == no ]] || fail "需要兼容 Python"
        ask "Python 3.9–3.13 解释器路径" "" "输入已有 Python 或虚拟环境内的绝对路径。" && python=$answer
        return 1
    fi
    if ! runtime driver </dev/null 2>/dev/null; then
        say "[FAIL] 缺少固定驱动 mysql-connector-python==9.4.0"
        [[ $batch == no ]] || exit 2
        ask "1 安装至新环境  2 更换解释器  3 重新检测" "" "不会修改系统 Python。" || return 1
        case $answer in
            1) install_driver ;;
            2) ask "解释器路径" "" "指定 Python 可执行文件。" && python=$answer ;;
        esac
        return 1
    fi
    say "[PASS] Python 和驱动 9.4.0"; say "  $python"
    if [[ $java != /* ]] || ! info=$(runtime java "$java" </dev/null); then
        [[ $batch == no ]] || fail "Java 不可用"
        ask "JDK 17/21 的 java 路径" "$java" "填写 bin/java 完整路径，直接回车重新检测。" && java=$answer
        return 1
    fi
    java=${info%$'\n'*}; java_id=${info##*$'\n'}
    say "[PASS] Java"; say "  $java"
    if [[ -z $jar ]]; then
        matches=()
        for candidate in "$root"/server/target/*.jar; do
            [[ -f $candidate ]] && runtime jar "$candidate" </dev/null >/dev/null && matches+=("$candidate")
        done
        if (( ${#matches[@]} == 1 )); then jar=${matches[0]}
        elif (( ${#matches[@]} > 1 )); then say "多个应用制品，请明确选择"; printf '  %s\n' "${matches[@]}" >&2
        fi
    fi
    if [[ $jar != /* ]] || ! jar_id=$(runtime jar "$jar" </dev/null); then
        [[ $batch == no ]] || fail "请用 --jar 指定唯一的参考应用可执行 JAR"
        ask "应用 JAR 路径" "" "输入已核对来源的 Spring Boot 应用绝对路径，留空重新发现。" && jar=$answer
        return 1
    fi
    say "[PASS] L3 应用结构，请另核对来源"; say "  $jar"; say "  SHA-256 $jar_id"
    [[ -w /tmp && -x /tmp && -x /usr/bin/env ]] || fail "需要可访问的临时目录和 env"
    runtime residue </dev/null || fail "无法核对临时目录，请检查访问权限"
    return 0
}

warning='跳过 Auth 签名密钥准备不会影响首次账户创建。但后续正常启动认证服务前，必须准备有效的 RSA 签名密钥并配置正确的密钥目录，否则应用可能无法正常启动或提供认证服务。'
key_action() {
    local action=$1 output before
    local options=()
    [[ $key_tool == /* && -x $key_tool && $key_dir == /* && $key_dir != / ]] || return 1
    before=$(runtime id "$key_tool" </dev/null) || return 1
    [[ -z $key_id || $key_id == "$before" ]] || return 1
    [[ $action != init ]] || options+=(--yes)
    output=$(/usr/bin/env -i PATH="$PATH" HOME="$HOME" "$key_tool" "$action" --directory "$key_dir" \
        --non-interactive "${options[@]}" --print-path </dev/null 2>/dev/null) || return 1
    [[ $output == /* && $output != *[[:cntrl:]]* && -d $output && $output -ef $key_dir ]] || return 1
    key_dir=$output; key_id=$before
}

prepare_keys() {
    say "【3/6 Auth 密钥】"
    if [[ $keys != skip || $batch == no ]]; then say "  $key_tool"; fi
    key_id=
    if [[ $batch == no ]]; then
        ask "1 检测已有  2 生成或复用  3 指定工具  4 跳过" "" "只调用可信 auth-key.sh，已安装的密钥将保留。" || return 1
        case $answer in
            1) keys=check ;; 2) keys=init ;;
            3) ask "密钥工具绝对路径" "$key_tool" "可以使用独立交付的 auth-key.sh。" && key_tool=$answer; return 1 ;;
            4) keys=skip ;; *) return 1 ;;
        esac
    fi
    if [[ $keys == skip ]]; then
        say "[警告] $warning"
        if [[ $batch == no ]]; then
            ask "确认跳过？输入 yes" no "回车返回密钥选择。" || return 1
            [[ $answer == yes ]] || return 1
        fi
        key_state=SKIP
        return 0
    fi
    if [[ $batch == no ]]; then
        ask "密钥目录" "$key_dir" "可信绝对路径，勿放在源码内。" || return 1
        key_dir=$answer
        say "  $key_tool"; say "  $key_dir"
        ask "确认调用 ${keys}？输入 yes" no "init 可创建永久密钥。" || return 1
        [[ $answer == yes ]] || return 1
    fi
    key_action "$keys" || { say "[FAIL] 请核对工具、目录权限、OpenSSL 3 和密钥完整性"; return 1; }
    key_state=PASS
    say "[PASS] 密钥目录"; say "  $key_dir"
}

preview() {
    local data
    data=$(runtime preview "$directory" </dev/null) || return 1
    actor=${data%%$'\n'*}; data=${data#*$'\n'}
    approval=${data%%$'\n'*}; data=${data#*$'\n'}
    login=${data%%$'\n'*}; data=${data#*$'\n'}
    nickname=${data%%$'\n'*}; digest=${data##*$'\n'}
}

summary() {
    say "【6/6 执行确认】"
    say "  $java"; say "  $jar"; say "  --bootstrap-admin · 非 Web · Profile $profile"
    say "  [PASS] 预检 $host:$port/$database · $user · TLS REQUIRED"
    say "  [$key_state] Auth 密钥"; [[ $key_state != PASS ]] || say "  $key_dir"
    say "  授权来源  ${directory:-本地已获准 · 确认后临时生成}"
    say "  部署主体 $actor · 审批 $approval · 账户 $login · 显示名 $nickname"
    say "  成功后一次性门闩永久关闭。首账户仅获得本人登录能力。"
}

launch() {
    local rc
    if [[ $key_state == PASS ]]; then key_action check || fail "密钥工具或有效安装已改变，请重新核对"; fi
    say "正在调用 Java，请等待回执…"
    # 管道末端直接启动监督进程，wait 可被 trap 打断；不把密码交给 env 的参数。
    printf '%s\n' "$db_pass" "$account_pass" | /usr/bin/env -i PATH=/usr/bin:/bin \
        "$python" -I -B -X utf8 "$helper" run "${connection[@]}" "$java" "$java_id" "$jar" "$jar_id" \
        "$directory" "$digest" "$actor" "$approval" "$login" "$nickname" &
    child=$!
    unset account_pass
    wait "$child"; rc=$?
    child=
    case $rc in
        0|6)
            say "[$key_state] Auth 密钥"
            [[ $key_state != SKIP ]] || say "正常启动前必须补齐有效 RSA 签名密钥和目录。"
            say "开户已提交，勿重跑。请 DBA 锁定专用开户账号，部署方撤回批准挂载，使用独立低权限运行账号。"
            exit "$rc" ;;
        10)
            if [[ $batch == no ]]; then
                back=9
                ask "确认授权仍有效并重新设置密码？输入 yes" no "仅接受 Java 明确的提交前密码拒绝。" || return
                if [[ $answer == yes ]]; then step=14; return; fi
            fi
            exit 4 ;;
        2) fail "制品或审批复核失败，或执行环境不可用。请重新核对。" ;;
        3) cancel ;;
        4) say "已停止。请核对审批、门闩或联系维护人员。"; exit 4 ;;
        *) say "[警告] 开户结果未知，禁止重试。请可信 DBA 核对账户、凭据和门闩。"; exit 5 ;;
    esac
}

say "首次账户初始化 · :b 返回  :h 帮助  :q 取消 · 密码区不解析导航"
if [[ $batch == yes ]]; then
    environment || exit 2
    preview || fail "外部批准目录、权限或内容无效"
    pair=$(runtime batch) || fail "需要两行 UTF-8 秘密及 EOF"
    db_pass=${pair%%$'\n'*}; account_pass=${pair#*$'\n'}; account_pass=${account_pass%.}; unset pair
    connection=("$profile" "$host" "$port" "$database" "$user")
    printf '%s\n' "$db_pass" | runtime probe "${connection[@]}" || fail "预检未通过"
    prepare_keys || exit 2
    summary
    launch
    exit 5
fi

while :; do
    back=$((step-1))
    if (( step <= 7 )); then unset db_pass; fi
    if (( step <= 14 )); then unset account_pass; fi
    case $step in
        1) environment || continue ;;
        2) say "【2/6 数据库 · 仅可信回环开发，TLS 加密，不验证证书身份】"
           ask "明确输入 Profile local" "$profile" "远程或正式连接请走受控 Java 入口。" || continue
           [[ $answer == local ]] || { say "仅限 local"; continue; }; profile=$answer ;;
        3) ask "数据库地址" "${host:-127.0.0.1}" "只允许 IPv4 回环 127.0.0.1。" || continue
           [[ $answer == 127.0.0.1 ]] || { say "只允许 127.0.0.1"; continue; }; host=$answer ;;
        4) ask "数据库端口" "${port:-3306}" "1–65535，无前导零。" || continue
           [[ $answer =~ ^[1-9][0-9]{0,4}$ && $answer -le 65535 ]] || { say "端口范围 1–65535"; continue; }; port=$answer ;;
        5) ask "数据库名" "$database" "1–64 位 ASCII 字母、数字或下划线。" || continue
           [[ $answer =~ ^[A-Za-z0-9_]{1,64}$ ]] || { say "库名格式无效"; continue; }; database=$answer ;;
        6) ask "专用开户数据库账号" "$user" "1–32 位字母、数字、点、横线、下划线，禁止管理员或运行账号。" || continue
           [[ $answer =~ ^[a-zA-Z0-9_.-]{1,32}$ && $answer != root && $answer != runtime && $answer != reference_runtime ]] ||
                { say "请使用专用账号"; continue; }; user=$answer ;;
        7) ask "回车输入数据库密码并预检" "" "请先核对目标。密码区按 Ctrl+C 取消。" || continue
           db_pass=$(runtime secret) || cancel
           connection=("$profile" "$host" "$port" "$database" "$user")
           ((attempts++))
           (( attempts <= 5 )) || fail "已达本次连接上限，请核实后再运行"
           if ! printf '%s\n' "$db_pass" | runtime probe "${connection[@]}"; then
               unset db_pass
               (( attempts < 5 )) || fail "已达本次连接上限，请核实后再运行"
               say "[FAIL] 预检未通过"
               ask "1 重输密码  2 改账号  3 改地址及端口  4 改库名  5 全部重填" "" "不会自动重试。TLS 故障请先核对服务端。" || continue
               case $answer in 2) step=6 ;; 3) step=3 ;; 4) step=5 ;; 5) step=2; host= port= database= user= profile= ;; esac
               continue
           fi
           say "[PASS] 仅证明连接与只读查询，Java 仍需核对实际业务条件。" ;;
        8) prepare_keys || continue ;;
        9) say "【4/6 部署授权】"
           ask "1 本机已有实际授权  2 外部批准目录" "" "生成文件不会授予部署权限。" || continue
           case $answer in
               1) ask "确认已获得真实部署及首次开户授权？输入 yes" no "必须有真实审批记录。" || continue
                  [[ $answer == yes ]] || continue
                  if [[ -n $directory ]]; then actor= approval= login= nickname=; fi
                  directory= ;;
               2) ask "批准目录绝对路径" "$directory" "目录 700/500，approval.properties 400，本人所有。" || continue
                  directory=$answer
                  preview || { say "[FAIL] 请核对文件、权限、所有者与四字段格式"; continue; }
                  step=14; continue ;;
               *) continue ;;
           esac ;;
        10) ask "部署主体 ID" "$actor" "输入真实正整数部署主体。" || continue
            [[ $answer =~ ^[1-9][0-9]{0,18}$ ]] || { say "需要正整数"; continue; }; actor=$answer ;;
        11) ask "审批编号" "$approval" "1–64 位字母、数字、点、下划线或横线，首位字母或数字。" || continue
            [[ $answer =~ ^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$ ]] || { say "审批编号格式无效"; continue; }; approval=$answer ;;
        12) ask "获准登录名" "$login" "按实际审批填写，业务格式由 Java 校验。" || continue
            [[ -n $answer ]] || continue; login=$answer ;;
        13) ask "显示名" "$nickname" "支持中文、空格与 Properties 特殊字符。" || continue
            nickname=$answer
            digest=$(runtime local "$actor" "$approval" "$login" "$nickname" </dev/null) ||
                { say "审批内容不合法或超过 4096 字节，请返回修改"; continue; } ;;
        14) [[ -z $directory ]] || back=9
            say "【5/6 设置首次账户密码】"
            ask "回车开始设置" "" "两次输入相同的单行 UTF-8，保留首尾空格。Ctrl+C 取消。" || continue
            say "首次账户密码"; account_pass=$(runtime secret) || cancel
            say "再次输入"; repeat=$(runtime secret) || cancel
            if [[ $repeat != "$account_pass" ]]; then unset repeat; say "两次密码不一致"; continue; fi
            unset repeat ;;
        15) summary
            ask "确认执行开户？输入 yes" no "默认取消。返回会丢弃账户密码。" || continue
            [[ $answer == yes ]] || cancel
            launch; continue ;;
    esac
    ((step++))
done
