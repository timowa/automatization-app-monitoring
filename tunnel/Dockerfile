FROM alpine:3.23
RUN apk add --no-cache openssh-client-default busybox-extras
COPY --chmod=0555 start /usr/local/bin/vk19-tunnel
COPY --chmod=0555 cgi-bin/metrics /srv/vk19/cgi-bin/metrics
ENTRYPOINT ["/usr/local/bin/vk19-tunnel"]
