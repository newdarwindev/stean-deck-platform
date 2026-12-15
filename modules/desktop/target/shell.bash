# Dedicated interactive Stean shell. Leave the operator's regular startup files alone.
if [[ -r $HOME/.bashrc ]]; then source "$HOME/.bashrc"; fi
export KUBECONFIG="$HOME/.kube/config" K3S_CONFIG_FILE=/dev/null
shopt -s histappend
PROMPT_COMMAND='history -a'
PS1='\[\e]2;\h\a\e[38;5;79m\]\u\[\e[38;5;110m\]@\[\e[38;5;81m\]\h  \[\e[38;5;146m\]\w \[\e[38;5;81m\]❯ \[\e[0m\]'
