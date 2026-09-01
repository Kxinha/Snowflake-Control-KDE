Name:           snowflake-tray
Version:        1.0.0
Release:        1%{?dist}
Summary:        Tray icon to run and tune a Tor Snowflake proxy

License:        MIT
URL:            https://github.com/gabrielmf1998/Snowflake-Tray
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
install -d %{buildroot}%{_datadir}/%{name}/snowflaketray
install -m 0644 snowflaketray/*.py %{buildroot}%{_datadir}/%{name}/snowflaketray/
install -Dm 0755 packaging/%{name} %{buildroot}%{_bindir}/%{name}
install -Dm 0644 packaging/%{name}.desktop \
    %{buildroot}%{_datadir}/applications/%{name}.desktop
for s in 48 64 128 256 512; do
    install -Dm 0644 assets/%{name}-${s}.png \
        %{buildroot}%{_datadir}/icons/hicolor/${s}x${s}/apps/%{name}.png
done
install -Dm 0644 assets/%{name}.svg \
    %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/%{name}.svg
install -Dm 0644 LICENSE %{buildroot}%{_datadir}/licenses/%{name}/LICENSE
install -Dm 0644 README.md %{buildroot}%{_datadir}/doc/%{name}/README.md

%files
%license LICENSE
%doc README.md
%{_bindir}/%{name}
%{_datadir}/%{name}/
%{_datadir}/applications/%{name}.desktop
%{_datadir}/icons/hicolor/*/apps/%{name}.*

%changelog
* Tue Sep 01 2026 Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com> - 1.0.0-1
- First release: 26 icon styles, 24 animations, live client count, full flag editor
