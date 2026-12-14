# Navigateur ph

Les dépôts `helium-macos` et `helium-windows` épinglent le même commit de
`PH-fr/helium`. Le portail reste dans `7-fr/ph.fr`. Pour une livraison commune,
modifier `portal-revision.txt` dans le socle, puis mettre à jour les deux
sous-modules vers le même commit de `main`. Le workflow **Check the shared ph
revision** vérifie le commit épinglé dans chaque dépôt de packaging.

La préparation réutilise les étapes Helium, puis applique la personnalisation
ph et embarque `home.js`, `home.css` et `public-sans.woff2`. La CI récupère
le portail épinglé. En développement, elle peut être remplacée par une copie
locale de ph.fr au moyen de `PH_DASHBOARD_SOURCE_DIR`. Pour fournir des assets
déjà compilés, renseigner à la fois `PH_HOME_ASSETS_DIR` et le SHA complet
`PH_DASHBOARD_REVISION`. Le fichier `ph-build.json` identifie les trois dépôts
utilisés pour un artefact.

## Distribution et recette

- **macOS** utilise le bundle `fr.ph.browser` et son profil ph. Configurer
  `PH_MACOS_TEAM_ID`, les entitlements et
  `PH_ACTIVATION_KEYCHAIN_ACCESS_GROUP` pour qualifier le Secure Enclave.
- **Windows** utilise le fournisseur Chromium adossé au TPM. Sans clé
  matérielle disponible, l’activation échoue avec le parcours de reprise
  habituel et la navigation reste accessible. Les installateurs utilisent le
  chemin `ph.fr\ph` et les identifiants ph.
- Les deux builds utilisent `PH_CONFIGURATION_ROOT_PUBLIC_KEY` et, si nécessaire,
  `PH_ACTIVATION_SERVER_ORIGIN`. Pour activer les mises à jour de distribution,
  configurer `PH_BROWSER_UPDATE_ORIGIN` et les clés de signature de la plateforme.
  Publier les flux par architecture sous `mac/appcast-*.xml` et
  `win/appcast-*.xml`.

Lancer `he build` puis `he run-demo` pour le portail local. Les commandes
`he activation-test` et `he cyber-demo` utilisent des profils distincts.
Le test de démarrage commun est `node helium-chromium/ph/check_ph_browser.mjs
<exécutable>` depuis le dépôt de packaging.
Il vérifie aussi le signal GPC sur un serveur HTTPS local avec des profils
jetables. Pour rejouer uniquement ce contrôle, lancer
`node helium-chromium/ph/check_ph_gpc.mjs <exécutable>`.
Un deuxième exécutable permet de vérifier qu’une mise à jour conserve le choix
de désactiver GPC sur un profil créé avec cette version précédente.

Compiler et exécuter `ph_activation_unittests` sur les deux plateformes.
Sur macOS, la passerelle Laravel se lance avec
`php tests/Integration/browser-device-native.php <ph_activation_unittests>`
depuis ph.fr. La recette de distribution utilise des binaires signés, une
officine de recette et, côté Windows, un poste x64 équipé d’un TPM.
