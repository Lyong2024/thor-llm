const state = { me: null, config: null };
export function setMe(me) {
    state.me = me;
}
export function getMe() {
    return state.me;
}
export function setConfig(config) {
    state.config = config;
}
export function getConfig() {
    return state.config;
}
export function can(permission) {
    if (!permission)
        return true;
    return state.me?.permissions.includes(permission) ?? false;
}
