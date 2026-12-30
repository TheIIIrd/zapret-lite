#!/usr/bin/env bats
load helper

setup() {
	setup_root
	PKG="$BATS_TEST_TMPDIR/pkg"
	build_pkg "$PKG" 1.10.2 72.13
	install_pkg "$PKG" >/dev/null
	etc="$ZL_PREFIX/etc/zapret-lite"
	base="$ZL_PREFIX/opt/zapret-lite"
}

@test "занятый префикс блокирует запись и удаление, но не чтение" {
	exec 8<"$ZL_PREFIX"
	flock -n 8
	run zl ipv6 on
	[ "$status" -ne 0 ]
	[[ "$output" == *"уже выполняется"* ]]
	run sh "$PKG/uninstall.sh" --purge
	[ "$status" -ne 0 ]
	zl status
	[ "$(cat "$etc/ipv6")" = off ]
}

@test "ошибка публикации настройки не выдаётся за успех" {
	printf '#!/bin/sh\nexit 1\n' >"$BATS_TEST_TMPDIR/fakebin/mv"
	chmod +x "$BATS_TEST_TMPDIR/fakebin/mv"
	run zl ipv6 on
	[ "$status" -ne 0 ]
	[ "$(cat "$etc/ipv6")" = off ]
	[ -z "$(find "$etc" -name 'ipv6.*')" ]
}

@test "отсутствие источника ipset сохраняет старый режим и список" {
	zl ipset none
	rm "$base/current/lists/ipset-all.full.txt"
	run zl ipset loaded
	[ "$status" -ne 0 ]
	[ "$(cat "$etc/ipset")" = none ]
	[ "$(cat "$etc/lists/ipset-all.txt")" = 203.0.113.113/32 ]
}

@test "use отклоняет файл вне манифеста и символическую ссылку" {
	extra="$base/current/strategies/extra.conf"
	cp "$base/current/strategies/general.conf" "$extra"
	run zl use extra
	[ "$status" -ne 0 ]
	ln -sf general.conf "$extra"
	run zl use extra
	[ "$status" -ne 0 ]
	[ "$(cat "$etc/strategy")" = general ]
}

@test "пустой update.url не мешает другим командам, запись не следует ссылке" {
	: >"$etc/update.url"
	zl status
	mkdir -p "$ZL_PREFIX/var/lib/zapret-lite"
	ln -s "$etc/strategy" "$ZL_PREFIX/var/lib/zapret-lite/update-check"
	printf '{"tag_name":"2.0"}' >"$BATS_TEST_TMPDIR/release"
	ZL_UPDATE_URL="file://$BATS_TEST_TMPDIR/release" zl check-update
	[ "$(cat "$etc/strategy")" = general ]
	grep -q '^latest=2.0$' "$ZL_PREFIX/var/lib/zapret-lite/update-check"
}

@test "неудачный запуск после отката возвращает поколение, список и службу" {
	build_pkg "$PKG-old" 1.10.0 72.13
	install_pkg "$PKG-old" >/dev/null
	cur=$(readlink "$base/current")
	prev=$(readlink "$base/previous")
	cp "$etc/lists/ipset-all.txt" "$BATS_TEST_TMPDIR/before"
	cat >>"$ZL_LIB/common.sh" <<'STUB'
zl_manage_systemd() { return 0; }
systemctl() {
	echo "$1" >>"$ZL_PREFIX/events"
	if [ "$1" = start ]; then
		[ "$(readlink "$ZL_CURRENT")" = "$EXPECTED" ]
	fi
}
STUB
	EXPECTED="$cur" run zl rollback
	[ "$status" -ne 0 ]
	[ "$(readlink "$base/current")" = "$cur" ]
	[ "$(readlink "$base/previous")" = "$prev" ]
	cmp "$etc/lists/ipset-all.txt" "$BATS_TEST_TMPDIR/before"
	[ "$(grep -c '^start$' "$ZL_PREFIX/events")" = 2 ]
}

@test "ссылка в настройках блокирует переустановку до записи" {
	echo keep >"$BATS_TEST_TMPDIR/other"
	ln -sf "$BATS_TEST_TMPDIR/other" "$etc/strategy"
	run install_pkg "$PKG" --strategy general
	[ "$status" -ne 0 ]
	[ "$(cat "$BATS_TEST_TMPDIR/other")" = keep ]
}

@test "таймер меняет расписание и не подтверждает неудачное отключение" {
	cat >>"$ZL_LIB/common.sh" <<'STUB'
zl_manage_systemd() { return 0; }
systemctl() { [ "$1" != disable ]; }
STUB
	zl auto-restart 7h
	conf="$ZL_PREFIX/etc/systemd/system/zapret-lite-restart.timer.d/interval.conf"
	grep -qx OnUnitActiveSec= "$conf"
	grep -qx OnActiveSec=7h "$conf"
	grep -qx OnUnitActiveSec=7h "$conf"
	run zl auto-restart off
	[ "$status" -ne 0 ]
	[ "$(cat "$etc/auto-restart")" = 7h ]
	[ -f "$conf" ]
}

@test "псевдонимы корня отклоняются при загрузке библиотеки" {
	for path in / //. /./ /tmp/..; do
		run env ZL_PREFIX="$path" dash -c '. "$1"' sh "$REPO/lib/common.sh"
		[ "$status" -ne 0 ]
	done
}
