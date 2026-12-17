// Version de l'application, enregistrée avec chaque réponse (§ 1.6), et commit du
// code construit. Injectés au build (package.json ; GITHUB_SHA ou git rev-parse HEAD).
declare const __VERSION_APP__: string;
declare const __COMMIT_APP__: string;

export const VERSION_APP: string = __VERSION_APP__;
export const COMMIT_APP: string = __COMMIT_APP__;
