FROM nginx:alpine

# Replace default site
RUN rm -rf /usr/share/nginx/html/*
COPY index.html styles.css app.js /usr/share/nginx/html/
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]
