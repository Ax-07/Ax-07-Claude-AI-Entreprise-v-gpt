"""08F.1 : hôte Qt expérimental, React local si WebEngine est disponible.

Le Studio réel est un QWidget enfant, sans réencastrement de fenêtres externes.
Le port et la session viennent uniquement du transport propriétaire existant.
Aucun serveur lancé, aucun navigateur externe lancé, aucun nouveau stockage.
"""
import argparse
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from ai_studio.studio import desktop_probe as probe


def diagnostic():
    result=probe.capabilities()
    result["platform"]=sys.platform
    try:
        from PySide6.QtCore import QLibraryInfo,qVersion
        result["qt_version"]=qVersion()
        plugins=Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath))/"webview"
        result["webview_plugins"]=sorted(p.name for p in plugins.iterdir() if p.is_file()) if plugins.is_dir() else []
    except (ImportError,OSError,RuntimeError):
        result["qt_version"]=None
        result["webview_plugins"]=[]
    return result


def host():
    from PySide6.QtCore import QUrl,QTimer,Qt
    from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QStackedWidget
    # QtWebEngine doit être importé avant QApplication.
    web=None
    if probe.capabilities()["webengine_candidate"]:
        try:
            from PySide6.QtWebEngineCore import (QWebEngineProfile,QWebEnginePage,QWebEngineUrlRequestInterceptor)
            from PySide6.QtWebEngineWidgets import QWebEngineView
            from PySide6.QtNetwork import QNetworkCookie
            web=True
        except (ImportError,OSError,RuntimeError):
            pass
    app=QApplication([sys.argv[0]])
    native=runpy.run_path(str(HERE/"studio_native_projects.py"))
    native["apply_style"](app)

    class Host(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("Command HQ | Qualification desktop — 08F.1")
            self.resize(1440,880)
            self.browser=None
            self.profile=None
            self.session=None
            self.started=False
            self.generation=0
            self.workspace=native["create_workspace"]()
            layout=QVBoxLayout(self)
            bar=QHBoxLayout()
            heading=QLabel("Command HQ · Hôte desktop expérimental")
            heading.setStyleSheet("font-weight:600;font-size:19px;")
            self.studio_button=QPushButton("Studio intégré")
            self.react_button=QPushButton("Interface React")
            bar.addWidget(heading,1)
            bar.addWidget(self.react_button)
            bar.addWidget(self.studio_button)
            layout.addLayout(bar)
            self.note=QLabel()
            self.note.setTextFormat(Qt.TextFormat.PlainText)
            self.note.setWordWrap(True)
            layout.addWidget(self.note)
            self.stack=QStackedWidget()
            self.stack.addWidget(self.workspace)
            layout.addWidget(self.stack,1)
            self.studio_button.clicked.connect(lambda:self.stack.setCurrentWidget(self.workspace))
            self.react_button.clicked.connect(self.open_react)
            self.timer=QTimer(self)
            self.timer.setInterval(250)
            self.timer.timeout.connect(self.refresh)
            self.timer.start()
            self.refresh()

        def refresh(self):
            current=self.workspace.session
            if current is not self.session:
                self.dispose_web()
                self.session=current
            self.react_button.setEnabled(bool(web and current is not None and
                                              self.workspace.future is None))
            if not web:
                self.note.setText("Studio Qt intégré disponible · moteur Qt WebEngine absent ou non chargeable. "
                                  "React reste accessible dans le navigateur habituel ; pas de deuxième moteur Qt installé.")
            elif current is None:
                self.note.setText("Connecte le Studio avec un lien propriétaire. Cette connexion remplace la session précédente. "
                                  "Le panneau React réutilisera ensuite cette même session locale.")

        def dispose_web(self):
            self.generation+=1
            self.started=False
            self.stack.setCurrentWidget(self.workspace)
            if self.browser is not None:
                self.browser.stop()
                self.stack.removeWidget(self.browser)
                self.browser.deleteLater()
                self.browser=None
            if self.profile is not None:
                self.profile.cookieStore().deleteAllCookies()
                self.profile.deleteLater()
                self.profile=None

        def open_react(self):
            if not web or self.workspace.session is None or self.workspace.future is not None:
                return
            self.refresh()
            if self.browser is not None:
                self.stack.setCurrentWidget(self.browser)
                return
            try:
                base,name,value=probe.cookie_parts(self.session)
            except ValueError:
                self.note.setText("Session locale invalide.")
                return
            port=self.session.port
            generation=self.generation

            class Interceptor(QWebEngineUrlRequestInterceptor):
                def interceptRequest(self,info):
                    url=info.requestUrl().toString()
                    if not probe.local_url(url,port):
                        info.block(True)

            class Page(QWebEnginePage):
                def acceptNavigationRequest(self,url,kind,is_main_frame):
                    return probe.local_url(url.toString(),port)

                def createWindow(self,kind):
                    return None

            # Profil sans nom : off-the-record. Le cookie n'est pas injecté
            # via JavaScript, n'apparaît ni dans une URL ni dans un fichier.
            self.profile=QWebEngineProfile(self)
            self.profile.setUrlRequestInterceptor(Interceptor(self.profile))
            self.profile.downloadRequested.connect(lambda download:download.cancel())
            self.browser=QWebEngineView()
            page=Page(self.profile,self.browser)
            self.browser.setPage(page)
            if hasattr(page,"permissionRequested"):
                page.permissionRequested.connect(lambda permission:permission.deny())
            else:
                page.featurePermissionRequested.connect(
                    lambda url,feature:page.setFeaturePermission(url,feature,QWebEnginePage.PermissionPolicy.PermissionDeniedByUser))
            self.stack.addWidget(self.browser)
            self.stack.setCurrentWidget(self.browser)
            self.note.setText("Préparation du panneau React local…")
            cookie=QNetworkCookie(name.encode("ascii"),value.encode("ascii"))
            cookie.setPath("/")
            cookie.setHttpOnly(True)
            cookie.setSameSitePolicy(QNetworkCookie.SameSite.Strict)
            cookies=self.profile.cookieStore()

            def added(received):
                if generation!=self.generation or self.started:
                    return
                if bytes(received.name())!=name.encode("ascii") or bytes(received.value())!=value.encode("ascii"):
                    return
                self.started=True
                try:
                    cookies.cookieAdded.disconnect(added)
                except RuntimeError:
                    pass
                self.browser.setUrl(QUrl(base+"/react-preview/index.html#/studio"))
                self.note.setText("React local et Studio Qt dans la même fenêtre. "
                                  "Navigation par boutons hôte ; actualise les révisions après une édition.")

            def timeout():
                if generation==self.generation and not self.started:
                    self.dispose_web()
                    self.note.setText("Session web non confirmée. Le Studio reste disponible.")

            def loaded(ok):
                if generation==self.generation and not ok:
                    self.note.setText("Chargement React non confirmé. Vérifie le build et la session locale.")

            self.browser.loadFinished.connect(loaded)
            cookies.cookieAdded.connect(added)
            cookies.setCookie(cookie,QUrl(base+"/"))
            QTimer.singleShot(8000,timeout)

        def closeEvent(self,event):
            # Le vrai widget conserve ses règles : un worker en cours peut
            # refuser la fermeture. Pas de destruction forcée du montage.
            if not self.workspace.close():
                event.ignore()
                return
            self.timer.stop()
            self.dispose_web()
            event.accept()

    window=Host()
    window.show()
    return app.exec()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check",action="store_true")
    mode.add_argument("--host",action="store_true")
    args=parser.parse_args()
    if args.check:
        print(json.dumps(diagnostic(),indent=2))
        return 0
    return host()


if __name__=="__main__":
    sys.exit(main())
