# Livraison de la branche validée et MFA en production

Préparation du 16 décembre 2026. Aucune publication en production ni modification de son authentification n’a été effectuée pendant cette préparation.

Le périmètre validé comprend toute la branche codex/admin-mfa, avec l’atelier des aventures, les avatars, les nouvelles interfaces, les liens Discord, le logo et la MFA obligatoire pour tous les comptes. Les essais utilisateur avec Yololaxe ont été déclarés réussis en préproduction. Les tests automatisés couvrent 80 cas front et 83 cas backend. L’enrôlement sur le projet isolé ne vaut pas enrôlement sur le projet de production.

## État constaté avant livraison

| Élément | Production | Préproduction |
| --- | --- | --- |
| Site | https://renblood-website.web.app | https://renblood-staging.web.app |
| Backend | https://renblood-backend-production.up.railway.app | https://renblood-backend-staging.up.railway.app |
| Base MongoDB | renblood_mongo | renblood_mongo_staging |
| Projet Firebase Auth | renblood-website | renblood-mfa-preprod-261215 |
| Identity Platform | À activer, type FIREBASE_AUTH | Actif |
| Google | Actif | Actif |
| TOTP | Désactivé | Actif |
| ACCOUNT_MFA_MODE | Absent, équivaut à off | required |
| ADMIN_MFA_MODE | Absent, équivaut à off | required |
| Vérification sans clé de service | Non configurée | FIREBASE_VERIFY_ONLY=true |
| Inscriptions publiques Firebase | Ouvertes | Fermées pour le test isolé |
| Facturation Google Cloud | Désactivée | Désactivée |

La version front en production est a103d171c189a63889852b5c487eb64378fa6a46. La version backend est 8d4b6142c973ef94521456ffd69eb0200f096434. Par rapport à ces versions, le lot applicatif préparé comprend 7 commits front et 5 commits backend, avant les ajouts de documentation et de traçabilité du build.

Aucune modification de modèles, migration Django, dépendances Python ou Dockerfile n’est présente dans le delta backend observé. Les nouvelles fonctionnalités de brouillons et d’avatars restent à exercer sur des données de recette. Ne pas lancer une migration bancaire, une fusion de PNJ, une copie de joueurs ou un transfert des identités de test pendant cette livraison.

## Séquence de publication

1. Vérifier les cibles au moment de publier. Railway doit indiquer production et renblood_mongo. Le projet Firebase doit être renblood-website et le site Hosting renblood-website. Conserver les clés Firebase et Minecraft existantes. FIREBASE_VERIFY_ONLY doit rester absent ou false. Ne pas importer les réglages, utilisateurs ni secrets TOTP du projet isolé. Conserver les domaines et méthodes de connexion existants.

2. Déployer le backend compatible avec ACCOUNT_MFA_MODE=off et ADMIN_MFA_MODE=off. Déployer ensuite le build front production, relié au backend production et au projet Firebase renblood-website. Vérifier /release.json, /api/health/, l’accueil, les fiches et une connexion Google. Les URL de préprod et l’identifiant du Firebase isolé doivent être absents du bundle de production.

3. Dans Authentication du seul projet renblood-website, passer à Firebase Authentication avec Identity Platform en conservant Spark et sans lier de compte de facturation. La console présente une limite de 3 000 utilisateurs actifs par jour et indique que cette mise à niveau ne s’annule pas. Vérifier ces conditions au moment de l’opération. Activer le fournisseur TOTP avec adjacentIntervals=1, en conservant les autres fournisseurs. Google est déjà activé, il n’est pas à recréer.

4. Régler ADMIN_MFA_MODE=optional en gardant ACCOUNT_MFA_MODE=off. Un administrateur de production ouvre /account/security, confirme le même compte Google, scanne le QR code dans son application et valide le code. Tester une nouvelle connexion Google suivie du TOTP, ainsi qu’un code erroné. Chaque opérateur saisit ses propres codes et conserve ses propres secrets. Aucune application n’est configurée à la place du titulaire.

5. Régler ACCOUNT_MFA_MODE=required et ADMIN_MFA_MODE=required sur Railway production. Redéployer la même révision pour prendre en compte ces variables. Les comptes existants non enrôlés sont redirigés vers Sécurité après Google. Un nouveau compte fait la même étape avant la création du personnage. Vérifier les cas ci-dessous puis surveiller les réponses 401, 403, 429 et 5xx.

La MFA est demandée lors d’une nouvelle authentification Firebase. Une session déjà vérifiée reste utilisable pendant sa validité. Actualiser la page charge la nouvelle politique pour les sessions ouvertes. Les jetons Google sans TOTP sont refusés par le backend dès l’activation du mode obligatoire.

## Recette de mise en service

| Cas | Résultat attendu |
| --- | --- |
| Ancien compte sans MFA | Google puis page Sécurité obligatoire, sans perte de sa fiche |
| Nouveau compte | Configuration MFA avant l’éditeur de personnage |
| Compte enrôlé | Google puis code de l’application |
| Mauvais code | Erreur explicite et possibilité de réessayer |
| Accès direct à /character sans MFA | Redirection vers /account/security |
| API authentifiée sans TOTP | 403 avec code MFA_REQUIRED |
| API authentifiée après TOTP | Autorisations habituelles, sans élévation de rôle |
| Session expirée | Reconnexion, sans modification de données |
| Menu ordinateur et téléphone | Sécurité du compte accessible |
| Application TOTP | QR code ou clé manuelle utilisable, sans affichage des secrets dans les logs |
| Minecraft | API de jeu, PNJ, quêtes, commerce et liaisons serveur accessibles avec leurs accès existants |
| Table de dés | Jet admin authentifié et résultat partagé, sans jeton diffusé |
| Discord | Retour OAuth et compte lié fonctionnels |
| Atelier, avatars et nouvelles pages | Création d’un brouillon de recette, prévisualisation et navigation fonctionnelles |
| Observabilité | Bonnes révisions exposées, absence de hausse anormale des erreurs |

L’enrôlement Firebase exige une adresse e-mail vérifiée. Le flux Google fournit cette vérification pour les comptes concernés. Références officielles consultées le 16 décembre 2026, [TOTP Firebase](https://firebase.google.com/docs/auth/web/totp-mfa) et [Identity Platform](https://firebase.google.com/docs/auth#identity-platform).

## Retour arrière

Si l’obligation empêche les joueurs d’accéder au site, régler ACCOUNT_MFA_MODE=off et ADMIN_MFA_MODE=off et redéployer le backend. Conserver le front compatible avec le TOTP. Cette mesure retire la barrière Renblood et conserve les facteurs déjà associés dans Firebase.

Un compte déjà enrôlé continuera à recevoir la demande de code Firebase. Ne pas restaurer l’ancien front dépourvu de ce parcours après des enrôlements. Ne pas supprimer globalement les facteurs et ne pas désactiver le fournisseur TOTP pour contourner l’incident.

Si le backend applicatif doit être restauré, sélectionner sa version précédente dans Railway et conserver le nouveau front compatible. Vérifier l’API et les connexions après restauration. Les nouvelles données de brouillons doivent être conservées. Aucune restauration globale de MongoDB n’est prévue pour ce lot.

Une perte de téléphone exige une vérification d’identité par un opérateur habilité, puis une récupération ciblée sur le bon UID du projet de production. Une réinitialisation ne doit jamais affecter les autres utilisateurs. La simple désactivation de l’obligation applicative ne supprime pas le facteur perdu.

## Limites de la préparation

Le test utilisateur a été effectué sur le Firebase isolé. La mise à niveau et le TOTP sont encore désactivés dans Firebase production. La recette complète en production sera effectuée pendant la livraison, après autorisation de publier. Les JAR Minecraft ne changent pas pour ce lot. Les opérations de compte de service et le panneau Django natif conservent leurs mécanismes d’authentification distincts.
