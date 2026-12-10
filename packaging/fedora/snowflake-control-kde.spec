%global bin snowflake-control

Name:           snowflake-control-kde
Version:        1.1.0
Release:        1%{?dist}
Summary:        Tray icon to run and tune a Tor Snowflake proxy

License:        MIT
URL:            https://github.com/Kxinha/Snowflake-Control-KDE
Source0:        %{name}-%{version}.tar.gz

BuildArch:      noarch

Requires:       python3
Requires:       python3-pyside6
Requires:       systemd
Recommends:     podman

%description
Snowflake puts a standalone Tor Snowflake proxy in the system tray. Start it,
stop it, set it to come back with the system, and edit every proxy flag -
capacity, ephemeral port range, metrics, STUN servers, DTLS fingerprinting -
without opening a terminal or hand-editing a quadlet unit.

The icon shows how many censored users you are carrying right now. The proxy
publishes no live client counter, so the count is derived either from the
journal (exact, needs the proxy's verbose flag) or from the UDP sockets it
holds (no flags needed, and exact once an ephemeral port range is set).

26 icon styles, 24 animations, a colour and an animation per state, a count
badge, and a Network tab that spells out why a restricted NAT keeps a proxy
idle and which port range to forward to fix it.

%prep
%autosetup -n %{name}-%{version}

%install
install -d %{buildroot}%{_datadir}/%{name}/snowflakecontrol
install -m 0644 snowflakecontrol/*.py %{buildroot}%{_datadir}/%{name}/snowflakecontrol/
install -Dm 0755 packaging/%{bin} %{buildroot}%{_bindir}/%{bin}
install -Dm 0644 packaging/%{bin}.desktop \
    %{buildroot}%{_datadir}/applications/%{bin}.desktop
for s in 48 64 128 256 512; do
    install -Dm 0644 assets/%{bin}-${s}.png \
        %{buildroot}%{_datadir}/icons/hicolor/${s}x${s}/apps/%{bin}.png
done
install -Dm 0644 assets/%{bin}.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{bin}.svg
install -Dm 0644 LICENSE %{buildroot}%{_datadir}/licenses/%{name}/LICENSE
install -Dm 0644 README.md %{buildroot}%{_datadir}/doc/%{name}/README.md

%files
%license LICENSE
%doc README.md
%{_bindir}/%{bin}
%{_datadir}/%{name}/
%{_datadir}/applications/%{bin}.desktop
%{_datadir}/icons/hicolor/*/apps/%{bin}.*

%changelog
* Thu Dec 10 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.1.0-1
- Looks for a new version every day and installs it from the menu

* Tue Sep 01 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.0-1
- First release: 26 icon styles, 24 animations, live client count, full flag editor
